# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus.preflight import check


class InstallerTests(unittest.TestCase):
    def plan(
        self,
        platform="ubuntu:24.04",
        mode="run",
        answer="s",
        docker=False,
        installed=False,
        failure="",
    ):
        with tempfile.TemporaryDirectory() as folder:
            if installed:
                (Path(folder) / "accounts.json").touch()
            # La ruta solo contiene dobles de prueba. Nunca puede ejecutar APT real.
            for name in ["sudo", "docker", "python3"] if docker else ["sudo"]:
                path = Path(folder) / name
                path.write_text('#!/bin/sh\necho "TEST $*"\n[ "$2" != "$FAIL_STEP" ]\n')
                path.chmod(0o700)
            return subprocess.run(
                [
                    "/bin/sh",
                    "-ec",
                    '. ./scripts/bootstrap.sh; mode=original; prepare_packages "$1" "$2"; '
                    'test "$mode" = original',
                    "test",
                    platform,
                    mode,
                ],
                env={"PATH": folder, "NEXUS_STATE": folder, "FAIL_STEP": failure},
                input=answer + "\n",
                text=True,
                capture_output=True,
            )

    def test_ubuntu_packages_only_after_confirmation(self):
        plan = self.plan()
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertIn("TEST apt-get update", plan.stdout)
        self.assertIn(
            "TEST apt-get --no-remove install python3 docker.io docker-compose-v2", plan.stdout
        )
        for option in (dict(answer=""), dict(platform="debian:13"), dict(mode="--check")):
            result = self.plan(**option)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("TEST apt-get", result.stdout)

    def test_maintenance_modes_do_not_start_panel_or_offer_service(self):
        with tempfile.TemporaryDirectory() as folder:
            for cmd, output in {"docker": "ok", "id": "1000", "python3": "$*"}.items():
                executable = Path(folder) / cmd
                executable.write_text(f'#!/bin/sh\necho "{output}"\n')
                executable.chmod(0o700)
            for args, module in [
                (["--backup", "list"], "nexus.backup list"),
                (["--backup", "create", "kuma"], "nexus.backup create kuma"),
                (["--link-project"], "nexus.link"),
            ]:
                result = subprocess.run(
                    ["./install.sh", *args],
                    env={
                        "PATH": folder + ":/usr/bin:/bin",
                        "DOCKER_HOST": "unix:///var/run/docker.sock",
                        "NEXUS_STATE": folder,
                    },
                    capture_output=True,
                    text=True,
                    check=True,
                )
                self.assertIn("-m " + module, result.stdout)
                self.assertNotIn("--enable-service", result.stdout)

    def test_existing_installation_skips_packages(self):
        result = self.plan(docker=True, platform="debian:13")
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("apt-get", result.stdout)

    def test_upgrade_requires_separate_consent_and_runs_before_dependencies(self):
        for version in ("22.04", "24.04", "26.04"):
            with self.subTest(version=version):
                plan = self.plan(platform="ubuntu:" + version, answer="s\ns")
                self.assertEqual(plan.returncode, 0, plan.stderr)
                output = plan.stdout
                update = output.index("TEST apt-get update --error-on=any")
                upgrade = output.index("TEST apt-get --no-remove --with-new-pkgs upgrade")
                install = output.index("TEST apt-get --no-remove install")
                self.assertLess(update, upgrade)
                self.assertLess(upgrade, install)
                self.assertIn("APT · Instalando", output)
        self.assertNotIn("upgrade", self.plan(answer="s\nn").stdout)

    def test_optional_upgrade_only_on_fresh_run_when_dependencies_present(self):
        result = self.plan(docker=True, answer="s")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("upgrade", result.stdout)
        self.assertNotIn("TEST apt-get --no-remove install", result.stdout)
        for option in (dict(answer="n"), dict(mode="--check"), dict(installed=True)):
            result = self.plan(docker=True, **option)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("TEST apt-get", result.stdout)

    def test_failed_apt_update_stops_before_upgrade_and_install(self):
        plan = self.plan(answer="s\ns", failure="update")
        self.assertNotEqual(plan.returncode, 0)
        self.assertIn("índices", plan.stderr)
        self.assertNotIn("--no-remove", plan.stdout)

    @patch("nexus.preflight.socket.socket")
    def test_port_conflict_no_writes(self, socket):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "new"
            socket.return_value.__enter__.return_value.bind.side_effect = OSError
            with self.assertRaisesRegex(ValueError, "NEXUS_PORT"):
                check(8787, path)
            self.assertFalse(path.exists())

    def test_invalid_port_or_web_directory(self):
        with self.assertRaises(ValueError):
            check(80, Path(".state"))
        with self.assertRaises(ValueError):
            check(8787, Path("web/private"))

    def test_quick_restart_accepts_closed_connections_but_not_live_listener(self):
        with tempfile.TemporaryDirectory() as folder, socket.socket() as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(("127.0.0.1", 0))
            address = server.getsockname()
            server.listen(1)
            with self.assertRaisesRegex(ValueError, "NEXUS_PORT"):
                check(address[1], Path(folder))
            with socket.create_connection(address, timeout=2) as client:
                connection, _ = server.accept()
                connection.close()
                self.assertEqual(client.recv(1), b"")
            server.close()
            check(address[1], Path(folder))

    def test_reject_remote_host(self):
        result = subprocess.run(
            ["./install.sh", "--check"],
            capture_output=True,
            env=dict(os.environ, DOCKER_HOST="tcp://example.invalid:2375"),
        )
        self.assertNotEqual(result.returncode, 0)

    def inspect_context(self, reply, status, *args, wsl=True):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            env = {
                "PATH": folder + ":/usr/bin:/bin",
                "NEXUS_STATE": str(root / "state"),
                "REPLY": reply,
                "STATUS": str(status),
            }
            if wsl:
                env["WSL_DISTRO_NAME"] = "Ubuntu"
            for name, script in {
                "id": "echo 1000",
                "uname": 'if [ "$1" = -r ]; then echo 6.8.0-generic; else echo Linux; fi',
                "docker": (
                    'if [ "$1 $2" = "context inspect" ]; then\n'
                    '    echo "$REPLY"; exit "$STATUS"\n'
                    "fi\necho unexpected >&2; exit 1"
                ),
                "sudo": "echo unexpected >&2; exit 1",
                "python3": "echo unexpected >&2; exit 1",
            }.items():
                path = root / name
                path.write_text("#!/bin/sh\n" + script + "\n")
                path.chmod(0o700)
            result = subprocess.run(
                ["./install.sh", *args], env=env, input="", text=True, capture_output=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("NEXUS ·", result.stdout)
            self.assertNotIn("unexpected", result.stderr)
            self.assertFalse((root / "state").exists())
            return result

    def test_failed_context_prints_wsl_guidance_even_when_docker_only_writes_stdout(self):
        for args in ((), ("--check",)):
            with self.subTest(args=args):
                result = self.inspect_context("private diagnostic", 1, *args)
                self.assertIn("WSL Integration", result.stderr)
                self.assertIn("docker context inspect", result.stderr)
                self.assertNotIn("private diagnostic", result.stdout + result.stderr)

    def test_context_failure_never_falls_back_to_default_socket(self):
        for reply, status in (("", 0), ("", 1), ("unix:///var/run/docker.sock", 1)):
            with self.subTest(reply=reply, status=status):
                result = self.inspect_context(reply, status, "--check", wsl=False)
                self.assertIn("docker context inspect", result.stderr)
                self.assertNotIn("WSL", result.stderr)

    def test_wsl_retry_inspects_context_again_after_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [
                    "/bin/sh",
                    "-eu",
                    "-c",
                    """
                    . ./scripts/bootstrap.sh
                    mode=run
                    docker() {
                        if [ ! -f "$FLAG" ]; then
                            : > "$FLAG"
                            return 1
                        fi
                        echo unix:///var/run/docker.sock
                    }
                    inspect_context
                    require_local_endpoint "$endpoint"
                    echo "$endpoint"
                    """,
                ],
                input="s\n",
                env={"FLAG": folder + "/first", "WSL_DISTRO_NAME": "Ubuntu"},
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Reintentar", result.stderr)
            self.assertIn("unix:///var/run/docker.sock", result.stdout)

    def test_native_service_start_requires_confirmation(self):
        for answer in ("n", "s"):
            with self.subTest(answer=answer):
                result = subprocess.run(
                    [
                        "/bin/sh",
                        "-eu",
                        "-c",
                        """
                        . ./scripts/bootstrap.sh
                        sudo() { echo "$*"; }
                        offer_engine_start
                        """,
                    ],
                    env={"PATH": "/nonexistent"},
                    input=answer + "\n",
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode == 0, answer == "s")
                self.assertEqual("systemctl start docker.service" in result.stdout, answer == "s")

    def test_wsl_still_requires_local_endpoint(self):
        result = self.inspect_context("tcp://example.invalid:2375", 0)
        self.assertIn("socket Unix", result.stderr)

import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus.preflight import check


class InstallerTests(unittest.TestCase):
    def plan(self, platform="ubuntu:24.04", mode="run", answer="s", docker=False):
        with tempfile.TemporaryDirectory() as folder:
            # La ruta solo contiene dobles de prueba. Nunca puede ejecutar APT real.
            for name in ["sudo", "docker", "python3"] if docker else ["sudo"]:
                path = Path(folder) / name
                path.write_text('#!/bin/sh\necho "TEST $*"\n')
                path.chmod(0o700)
            return subprocess.run(
                [
                    "/bin/sh",
                    "-ec",
                    '. ./scripts/bootstrap.sh; prepare_packages "$1" "$2"',
                    "test",
                    platform,
                    mode,
                ],
                env={"PATH": folder},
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

    def test_existing_installation_skips_packages(self):
        result = self.plan(docker=True, platform="debian:13")
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("apt-get", result.stdout)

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

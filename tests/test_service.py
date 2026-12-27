# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus import service
from nexus.__main__ import main, notify_ready
from nexus.access import Access
from nexus.accounts import Accounts
from nexus.gateway import Gateway
from nexus.storage import JsonStore, locked_directory

ROOT = Path("/home/operador/nexus")
STATE = ROOT / ".state"


class ServiceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)
        self.target = self.directory / service.UNIT

    def test_service_uses_owner_and_only_expected_settings(self):
        unit = service.render_unit(ROOT, STATE, 1000, 18787, "local:v1")
        for line in [
            "User=1000",
            "SupplementaryGroups=docker",
            "NoNewPrivileges=yes",
            "StandardOutput=null",
            "Type=notify",
            "ProtectSystem=strict",
            f"ReadWritePaths={STATE}",
            "Environment=NEXUS_PORT=18787",
            "Environment=NEXUS_MODEL=local:v1",
            "Restart=on-failure",
        ]:
            self.assertIn(line, unit.splitlines())
        self.assertNotIn("sudo", unit)
        self.assertNotIn("install.sh", unit)

    def test_no_interpolation_in_unit(self):
        for root, directory, uid, port, model in [
            (ROOT, STATE, 0, 8787, ""),
            (ROOT, STATE, 1000, 80, ""),
            (ROOT, STATE, 1000, 8787, "abc\nUser=root"),
            (ROOT, STATE, 1000, 8787, "%u"),
            (ROOT, Path("/tmp/estado"), 1000, 8787, ""),
            (ROOT, Path("/home/user/../estado"), 1000, 8787, ""),
            (Path("/home/test\nExecStart=/bin/false"), STATE, 1000, 8787, ""),
        ]:
            with (
                self.subTest(root=root, directory=directory, model=model),
                self.assertRaises(ValueError),
            ):
                service.render_unit(root, directory, uid, port, model)

    def test_bootstrap_or_missing_state_refused_in_service_mode(self):
        with locked_directory(self.directory, create=True):
            pass
        with (
            patch.dict(os.environ, NEXUS_STATE=str(self.directory), NOTIFY_SOCKET="/unused"),
            patch("nexus.__main__.serve_panel") as panel,
            patch("nexus.__main__.secrets.token_urlsafe") as token,
        ):
            with self.assertRaises(SystemExit):
                main(service=True)
            Accounts(self.directory).add("operador", "clave de prueba temporal")
            os.environ["NOTIFY_SOCKET"] = "/unused"
            with self.assertRaises(FileNotFoundError):
                main(service=True)
            self.assertFalse((self.directory / "state.json").exists())
            panel.assert_not_called()
            token.assert_not_called()

    def test_initial_enrollment_is_limited_and_returns_no_session(self):
        access = Access(Accounts(self.directory), "link")
        gate = Gateway({}, access, None, registration_only=True)

        def post(path, auth):
            return gate.dispatch(
                json.dumps(
                    ["/api/" + path, auth, dict(name="operador", password="x" * 24)]
                ).encode()
            )

        self.assertEqual(post("login", "")[0], 403)
        self.assertEqual(post("register", "Bearer invalid")[0], 401)
        self.assertFalse(gate.registered)
        self.assertEqual(post("register", "Bearer link"), (200, {"registered": True}))
        self.assertTrue(gate.registered)
        self.assertEqual(post("register", "Bearer link")[0], 403)
        self.assertEqual(post("login", "")[0], 403)
        self.assertTrue(Accounts(self.directory).verify("operador", "x" * 24))

    def test_initial_enrollment_refuses_existing_accounts(self):
        Accounts(self.directory).add("operador", "x" * 24)
        with (
            patch.dict(os.environ, NEXUS_STATE=str(self.directory)),
            patch("nexus.__main__.serve_panel") as panel,
        ):
            with self.assertRaises(SystemExit):
                main(registration_only=True)
            panel.assert_not_called()

    def test_readiness_notification(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
            receiver.settimeout(1)
            address = str(self.directory / "notify")
            receiver.bind(address)
            notify_ready(address)
            self.assertEqual(receiver.recv(32), b"READY=1")

    def test_inventory_handles_absent_and_vendor_units_without_masking_errors(self):
        with patch.object(service, "TARGET", self.target), patch("subprocess.check_output") as run:
            run.return_value = "docker.service enabled enabled\nnexus-tfg-worker.service disabled\n"
            self.assertFalse(service.unit_exists())
            self.assertNotIn(service.UNIT, run.call_args.args[0])
            run.return_value += "nexus-tfg.service masked enabled\n"
            self.assertTrue(service.unit_exists())
            run.side_effect = subprocess.CalledProcessError(1, "systemctl")
            with self.assertRaises(subprocess.CalledProcessError):
                service.unit_exists()

    def test_foreign_unit_is_untouched(self):
        self.target.write_text("[Service]\nUser=1234\n")
        with (
            patch.object(service, "TARGET", self.target),
            patch.object(service, "privileged") as sudo,
        ):
            with self.assertRaises(ValueError):
                service.remove()
            with self.assertRaises(ValueError):
                service.enable()
            sudo.assert_not_called()

    def test_cancel_before_sudo_and_rollback_on_failure(self):
        with locked_directory(self.directory, create=True):
            Accounts(self.directory).add("operador", "clave de prueba temporal")
            JsonStore(self.directory).load()
        with (
            patch.dict(os.environ, NEXUS_STATE=str(self.directory), clear=True),
            patch.object(service, "TARGET", self.target),
            patch("subprocess.check_output", return_value=""),
            patch.object(Path, "is_socket", return_value=True),
            patch.object(service, "check"),
            patch.object(service, "render_unit", return_value="verified"),
            patch.object(service, "publish") as publish,
            patch.object(service, "privileged") as sudo,
            patch.object(service, "remove") as remove,
            patch("builtins.input", side_effect=["n", "s"]),
            patch("builtins.print"),
        ):
            with self.assertRaises(SystemExit):
                service.enable()
            publish.assert_not_called()
            sudo.assert_not_called()
            remove.assert_not_called()
            sudo.side_effect = ["", subprocess.CalledProcessError(1, "systemctl")]
            with self.assertRaises(subprocess.CalledProcessError):
                service.enable()
            publish.assert_called_once_with("verified")
            remove.assert_called_once_with()

    def test_publish_never_overwrites_a_competing_unit(self):
        stage = "/etc/systemd/system/.nexus-tfg.12345678"
        with patch.object(
            service, "privileged", side_effect=[stage, "", FileExistsError, ""]
        ) as sudo:
            with self.assertRaises(FileExistsError):
                service.publish("verified")
            self.assertEqual(
                sudo.call_args_list[2].args, ("/usr/bin/ln", "-T", stage, str(service.TARGET))
            )
            sudo.assert_called_with("/usr/bin/unlink", stage)

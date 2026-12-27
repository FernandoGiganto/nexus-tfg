# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import tempfile
import unittest
from pathlib import Path

from nexus.compose import Compose
from nexus.storage import JsonStore, private_directory


class IsolationTests(unittest.TestCase):
    def test_refuse_shared_state(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            directory.chmod(0o750)
            with self.assertRaises(PermissionError):
                private_directory(directory)

    def test_no_symlinks_for_control_files(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            for name in (
                "lock",
                "state.json",
                "state-web-2.json",
                "state-kuma.json",
                "state-gitea.json",
                "accounts.json",
            ):
                with self.subTest(name=name):
                    path = directory / name
                    path.symlink_to(directory / "elsewhere")
                    with self.assertRaises(PermissionError):
                        private_directory(directory)
                    path.unlink()

    def test_private_state_file(self):
        with tempfile.TemporaryDirectory() as root:
            store = JsonStore(Path(root))
            store.load()
            self.assertEqual(store.file.stat().st_mode & 0o777, 0o600)

    def test_container_limits(self):
        web = json.loads(Compose("nexus-123456abcdef").template("a" * 32))["services"]["web"]
        self.assertEqual(web["cap_drop"], ["ALL"])
        self.assertTrue(web["read_only"])
        self.assertEqual(web["user"], "101:101")
        self.assertIn("no-new-privileges:true", web["security_opt"])
        self.assertRegex(web["image"], r"@sha256:[a-f0-9]{64}$")
        self.assertEqual(web["ports"], ["127.0.0.1::8080"])
        self.assertNotIn("volumes", web)
        self.assertFalse(web.get("privileged", False))

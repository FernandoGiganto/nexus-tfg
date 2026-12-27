# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import os
import subprocess
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from nexus import service
from nexus.accounts import Accounts
from nexus.catalog import NGINX
from nexus.domain import Site
from nexus.registry import Registry, security_patch
from nexus.security import component
from nexus.storage import JsonStore, locked_directory
from nexus.updates import NAMESPACE, import_patch, load_nginx


class SignedUpdates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = self.root / "state"
        with locked_directory(self.state, create=True):
            pass
        self.key = self.root / "release"
        self.authority = self.state / "patch-authority.pub"
        self.manifest = self.root / "patch.json"
        self.history = self.state / "patches.json"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.key], check=True)
        self.authority.write_bytes(self.key.with_suffix(".pub").read_bytes())
        self.base = {
            "from": NGINX.image,
            "version": "1.30.10",
            "expires": int(time.time()) + 600,
            "digest": "sha256:" + "a" * 64,
        }

    def sign(self, fields=None, *, namespace=NAMESPACE, raw=None):
        data = raw or json.dumps(self.base | (fields or {}))
        self.manifest.write_text(data)
        proof = subprocess.run(
            ["ssh-keygen", "-q", "-Y", "sign", "-n", namespace, "-f", self.key],
            input=data.encode(),
            stdout=subprocess.PIPE,
            check=True,
        )
        Path(str(self.manifest) + ".sig").write_bytes(proof.stdout)

    def test_chain_preserves_installed_images_and_applies_to_profiles(self):
        registry = Registry(self.state, create=True)
        site = registry.add(dict(name="Docs", template="web", memory=80, processes=45))
        self.sign()
        first = import_patch(self.state, self.manifest)
        self.sign({"from": first.image, "digest": "sha256:" + "b" * 64, "version": "1.30.11"})
        second = import_patch(self.state, self.manifest)
        with patch("nexus.updates.time.time", return_value=self.base["expires"] + 1):
            current = Registry(self.state, create=False)
        self.assertEqual(current.entries[Site.FIRST].recipe, second)
        self.assertEqual(current.entries[site].recipe.image, second.image)
        self.assertEqual(current.entries[site].recipe.memory_mb, 80)
        for previous in [NGINX, first]:
            self.assertTrue(second.accepts(previous.image))
            self.assertTrue(security_patch(second).applicable(previous.image))
            self.assertEqual(component(second, previous.image).version, previous.version)
        self.assertFalse(security_patch(second).applicable(second.image))
        self.assertEqual(self.history.stat().st_mode & 0o777, 0o600)

    def test_expired_replay_downgrade_and_changed_repository(self):
        for fields in [
            dict(expires=0),
            dict(expires=True),
            dict(version="1.30.8"),
            dict(version="1.31.2"),
            dict(version="1.30.10/other"),
            dict(digest=NGINX.image.split("@")[1]),
            dict(command="echo"),
            {"from": "another"},
            dict(digest="sha256:0"),
        ]:
            with self.subTest(fields=fields):
                self.sign(fields)
                with self.assertRaises(ValueError):
                    import_patch(self.state, self.manifest)
                self.assertFalse(self.history.exists())
        self.sign()
        import_patch(self.state, self.manifest)
        original = self.history.read_bytes()
        with self.assertRaises(ValueError):
            import_patch(self.state, self.manifest)
        self.assertEqual(original, self.history.read_bytes())

    def test_exact_bytes_namespace_and_authority(self):
        self.sign(namespace="other")
        with self.assertRaises(ValueError):
            import_patch(self.state, self.manifest)
        self.sign()
        self.manifest.write_text(self.manifest.read_text() + "\n")
        with self.assertRaises(ValueError):
            import_patch(self.state, self.manifest)
        self.sign(raw='{"version":"1.30.12",' + json.dumps(self.base)[1:])
        with self.assertRaises(ValueError):
            import_patch(self.state, self.manifest)
        self.sign()
        other = self.root / "other"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", other], check=True)
        self.authority.write_bytes(other.with_suffix(".pub").read_bytes())
        with self.assertRaises(ValueError):
            import_patch(self.state, self.manifest)
        self.authority.write_text(self.authority.read_text() * 2)
        with self.assertRaises(ValueError):
            import_patch(self.state, self.manifest)
        self.assertFalse(self.history.exists())

    def test_service_accepts_state_with_imported_image_before_confirmation(self):
        self.sign()
        recipe = import_patch(self.state, self.manifest)
        store = JsonStore(self.state, recipe=recipe)
        store.save(replace(store.load(), image=recipe.image))
        Accounts(self.state).add("operador", "x" * 24)
        with (
            patch.dict(os.environ, NEXUS_STATE=str(self.state), clear=True),
            patch.object(service, "unit_exists", return_value=False),
            patch.object(Path, "is_socket", return_value=True),
            patch.object(service, "check"),
            patch.object(service, "render_unit", return_value="verified"),
            patch.object(service, "confirm", side_effect=SystemExit) as confirm,
            patch.object(service, "publish") as publish,
            patch("builtins.print"),
            self.assertRaises(SystemExit),
        ):
            service.enable()
        confirm.assert_called_once()
        publish.assert_not_called()

    def test_recheck_on_startup(self):
        self.sign()
        import_patch(self.state, self.manifest)
        self.history.write_text(self.history.read_text().replace("1.30.10", "1.30.11"))
        with self.assertRaises(ValueError):
            load_nginx(self.state)

    def test_lock_size_and_symlinks(self):
        self.sign()
        with locked_directory(self.state, create=False), self.assertRaises(BlockingIOError):
            import_patch(self.state, self.manifest)
        self.manifest.write_text("x" * 4097)
        with self.assertRaises(ValueError):
            import_patch(self.state, self.manifest)
        self.manifest.unlink()
        self.manifest.symlink_to(self.authority)
        with self.assertRaises(ValueError):
            import_patch(self.state, self.manifest)
        self.assertFalse(self.history.exists())

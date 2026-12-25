import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from nexus.access import Access
from nexus.accounts import Accounts
from nexus.application import Conflict
from nexus.catalog import GITEA, KUMA, NGINX
from nexus.compose import Compose
from nexus.domain import ProfileId, Site
from nexus.gateway import Gateway
from nexus.registry import MAX_PROFILES, Registry
from nexus.storage import JsonStore

PROFILE = dict(name="Biblioteca", template="web", memory=96, processes=48)


class Profiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = Registry(self.root, create=True)
        self.access = Access(Accounts(self.root), "link")
        self.gateway = Gateway(self.registry.labs, self.access, None, registry=self.registry)
        self.admin = "Bearer " + self.access.register("Bearer link", "admin", "a" * 24)

    def send(self, path, fields=None, auth=None):
        frame = ["/api/" + path, self.admin if auth is None else auth]
        if fields is not None:
            frame.append(fields)
        return self.gateway.dispatch(json.dumps(frame).encode())

    def test_scoped_chat_and_persistent_reader(self):
        self.assertEqual(self.send("profiles", PROFILE, "")[0], 401)
        code, profile = self.send("profiles", PROFILE)
        self.assertEqual(code, 200)
        key = profile["site"]
        self.assertRegex(key, "^p-[0-9a-f]{24}$")
        self.assertFalse(profile["installed"])
        self.assertTrue(profile["can_delete"])
        path = f"services/{key}/"
        code, chat = self.send(path + "chat", dict(message="Instala Biblioteca", mode="local"))
        self.assertEqual(code, 200)
        self.assertEqual(chat["review"]["plan"]["memory"], 96)
        self.assertFalse(chat["review"]["events"])
        self.assertNotEqual(profile["project"], self.send("overview")[1]["project"])
        self.assertEqual(self.send("viewer", dict(name="ana", password="x" * 24, site=key))[0], 200)
        viewer = "Bearer " + self.access.login("ana", "x" * 24)
        data = self.send("overview", auth=viewer)[1]
        self.assertEqual([row["id"] for row in data["sites"]], [key])
        self.assertFalse(set(data) & {"templates", "can_delete", "viewers", "security"})
        for route, body in [
            ("profiles", PROFILE),
            ("profiles/delete", dict(id=key)),
            ("state", None),
            (path + "install", None),
            (path + "chat", {}),
        ]:
            self.assertEqual(self.send(route, body, viewer)[0], 403)
        self.assertEqual(self.send("profiles/delete", dict(id=key))[0], 409)
        self.assertEqual(Accounts(self.root).users["ana"].site, key)
        reload = Registry(self.root, create=False)
        self.assertEqual(reload.labs[key].state.project, profile["project"])
        self.assertEqual(self.send("revoke", dict(name="ana"))[0], 200)
        self.assertEqual(self.send("profiles/delete", dict(id=key))[0], 200)
        self.assertEqual(self.send(path + "state")[0], 404)
        self.assertNotIn(key, Registry(self.root, create=False).labs)
        self.assertEqual(self.send("viewer", dict(name="ana", password="x" * 24, site=key))[0], 400)

    def test_only_bounded_parameters(self):
        for update in (
            dict(image="latest"),
            dict(command="echo"),
            dict(template="web-2"),
            dict(template=[]),
            dict(name="web/.."),
            dict(name="Sitio 1"),
            dict(name="Gitea"),
            dict(name="a" * 19),
            dict(memory=True),
            dict(memory=63),
            dict(processes=129),
            dict(processes=32.0),
            dict(id="web"),
        ):
            with self.subTest(update=update):
                self.assertEqual(self.send("profiles", PROFILE | update)[0], 400)
        self.assertFalse(self.registry.file.exists())
        self.assertFalse(list(self.root.glob("state-p-*")))
        self.assertEqual(self.send("profiles/delete", dict(id="web"))[0], 400)
        for i in range(MAX_PROFILES):
            self.registry.add(PROFILE | dict(name=f"Web {i}"))
        with self.assertRaises(Conflict):
            self.registry.add(PROFILE)

    def test_fixed_templates_and_protected_storage(self):
        for site, base in [(Site.KUMA, KUMA), (Site.GITEA, GITEA)]:
            key = self.registry.add(
                dict(name="Datos " + site.value, template=site.value, memory=768, processes=220)
            )
            recipe = self.registry.entries[key].recipe
            self.assertEqual(recipe, replace(base, memory_mb=768, processes=220))
            config = Compose("nexus-123456abcdef", recipe)._service()
            expected = Compose("nexus-123456abcdef", base)._service()
            self.assertEqual(config, expected | dict(mem_limit="768m", pids_limit=220))
            store = JsonStore(self.root, key, recipe)
            store.save(replace(store.load(), retained=("a" if site == Site.KUMA else "b") * 32))
            with self.assertRaises(Conflict):
                Registry(self.root, create=False).discard(key)

    def test_failed_registration_never_publishes_profile(self):
        with patch("nexus.registry.write_private", side_effect=OSError):
            self.assertEqual(self.send("profiles", PROFILE)[0], 503)
        self.assertEqual(set(self.registry.labs), set(Site))
        self.assertFalse(self.registry.file.exists())

    def test_invalid_or_missing_state_blocks_start(self):
        key = self.registry.add(PROFILE)
        store = JsonStore(self.root, key, NGINX)
        store.file.unlink()
        with self.assertRaises(FileNotFoundError):
            Registry(self.root, create=True)
        store.file.symlink_to(self.root / "state.json")
        with self.assertRaises(PermissionError):
            Registry(self.root, create=False)
        for raw in ("../../state", "web", "p-" + "f" * 23, 123):
            with self.assertRaises(ValueError):
                ProfileId(raw)

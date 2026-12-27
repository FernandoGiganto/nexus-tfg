# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from nexus.__main__ import open_labs
from nexus.accounts import Accounts
from nexus.domain import Resources, Site, State, Status
from nexus.storage import JsonStore


class ServiceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.original = State(
            project="nexus-123456abcdef",
            installed=True,
            auto=True,
            attempted=True,
            events=((1.0, "Anterior"),),
            status=Status.HEALTHY,
            port=12345,
            resources=Resources("a" * 64, "b" * 64, "c" * 32),
        )
        self.primary = JsonStore(self.root)
        self.primary.save(self.original)

    def test_upgrade_preserves_project_and_spent_attempt(self):
        before = self.primary.file.read_bytes()
        labs = open_labs(self.root, create=False)
        self.assertEqual(self.primary.file.read_bytes(), before)
        self.assertEqual(
            labs[Site.FIRST].state, replace(self.original, status=Status.VERIFYING, port=None)
        )
        other = labs[Site.SECOND].state
        self.assertNotEqual(other.project, self.original.project)
        self.assertEqual(other, State(other.project))
        self.assertEqual(open_labs(self.root, create=False)[Site.SECOND].state, other)

    def test_duplicate_identity_rejected_before_monitors_start(self):
        other = replace(self.original, project="nexus-aaaaaabbbbbb")
        for state in [
            State(self.original.project),
            replace(other, resources=Resources("a" * 64, "d" * 64, None)),
            replace(other, resources=Resources("e" * 64, "b" * 64, None)),
            replace(other, resources=Resources("e" * 64, "d" * 64, "c" * 32)),
        ]:
            JsonStore(self.root, Site.SECOND).save(state)
            with self.assertRaises(ValueError):
                open_labs(self.root, create=False)

    @patch("nexus.accounts.derive", return_value="0" * 64)
    def test_old_reader_is_limited_to_first_site_and_new_scope_persists(self, derive):
        accounts = Accounts(self.root)
        accounts.add("admin", "ejemplo de prueba local")
        accounts.add("lector", "ejemplo de prueba local")
        file = self.root / "accounts.json"
        data = json.loads(file.read_text())
        data["version"] = 1
        for record in data["users"].values():
            del record["site"]
        file.write_text(json.dumps(data))
        legacy = Accounts(self.root)
        legacy.add("otro", "ejemplo de prueba local", site=Site.SECOND)
        updated = Accounts(self.root)
        self.assertIs(updated.users["lector"].site, Site.FIRST)
        self.assertIs(updated.users["otro"].site, Site.SECOND)
        data = json.loads(file.read_text())
        del data["users"]["otro"]["site"]
        file.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            Accounts(self.root)

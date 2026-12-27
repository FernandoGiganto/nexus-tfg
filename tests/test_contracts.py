# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import tempfile
import unittest
from itertools import product
from pathlib import Path

from nexus.domain import Action, State, Status
from nexus.storage import JsonStore


class TestContracts(unittest.TestCase):
    def test_only_one_combination_authorizes_start(self):
        allowed = []
        for status, installed, auto, attempted in product(Status, *([(False, True)] * 3)):
            state = State("test", installed, auto, attempted, status)
            if state.permits_recovery():
                allowed.append(state)
        self.assertEqual(allowed, [State("test", True, True, False, Status.STOPPED)])

    def test_monitor_is_not_a_command(self):
        with self.assertRaises(ValueError):
            Action("monitor")

    def test_previous_state_format_and_invalid_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            store = JsonStore(Path(directory))
            data = dict(
                project="nexus-123456abcdef",
                installed=True,
                auto=False,
                attempted=False,
                status="Detenido",
                port=None,
                events=[[1, "Prueba"]],
            )
            store.file.write_text(json.dumps(data))
            self.assertFalse(store.load().permits_recovery())
            for key, value in [("auto", "false"), ("attempted", 0), ("project", "other")]:
                with self.subTest(field=key), self.assertRaises(ValueError):
                    store.file.write_text(json.dumps({**data, key: value}))
                    store.load()

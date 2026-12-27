# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.application import Conflict, Lab, OwnershipError, Runtime, Unavailable
from nexus.catalog import NGINX
from nexus.compose import Compose
from nexus.domain import Action, Observation, Resources, Status
from nexus.ollama import diagnose
from nexus.storage import JsonStore


class TestLab(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = JsonStore(Path(directory.name))
        self.runtime = Mock(spec=Runtime)
        self.resources = Resources("a" * 64, "b" * 64, "c" * 32)
        self.runtime.create.return_value = self.resources
        self.runtime.probe.return_value = Observation(Status.HEALTHY, 8000)
        self.lab = Lab(self.store, self.runtime, self.store.load())

    def test_policy_survives_restart(self):
        self.lab.run(Action.INSTALL)
        self.runtime.start.reset_mock()
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        self.lab.monitor()
        self.runtime.start.assert_not_called()
        self.lab.run(Action.ARM)
        self.runtime.start.side_effect = Unavailable
        with self.assertRaises(Unavailable):
            self.lab.monitor()
        restored = Lab(self.store, self.runtime, self.store.load())
        restored.monitor()
        self.runtime.start.assert_called_once_with(self.resources)
        self.assertTrue(restored.state.attempted)

    def test_failed_write_does_not_authorize_recovery(self):
        self.lab.run(Action.INSTALL)
        self.runtime.start.reset_mock()
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        self.lab.monitor()
        self.lab.run(Action.ARM)
        with patch.object(self.store, "save", side_effect=OSError), self.assertRaises(OSError):
            self.lab.monitor()
        self.runtime.start.assert_not_called()
        self.assertFalse(self.lab.state.attempted)

    def test_interruption_after_saving_attempt_requires_new_permission(self):
        self.lab.run(Action.INSTALL_ARMED)
        self.runtime.start.reset_mock()
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        save = self.store.save

        def interrupt_after_commit(state):
            save(state)
            if state.attempted:
                raise InterruptedError("Simulación de interrupción antes del arranque")

        with patch.object(self.store, "save", side_effect=interrupt_after_commit):
            with self.assertRaises(InterruptedError):
                self.lab.monitor()
        self.runtime.start.assert_not_called()

        restored = Lab(self.store, self.runtime, self.store.load())
        self.assertTrue(restored.state.attempted)
        restored.monitor()
        self.runtime.start.assert_not_called()

        restored.run(Action.ARM)
        self.runtime.probe.side_effect = [
            Observation(Status.STOPPED),
            Observation(Status.HEALTHY, 8000),
        ]
        restored.monitor()
        self.runtime.start.assert_called_once_with(self.resources)
        self.assertEqual(restored.state.status, Status.HEALTHY)

    def test_changed_port_is_persisted(self):
        self.lab.run(Action.INSTALL)
        self.runtime.start.reset_mock()
        self.runtime.probe.return_value = Observation(Status.HEALTHY, 9000)
        self.lab.monitor()
        self.assertEqual(self.store.load().port, 9000)

    def test_refuse(self):
        with self.assertRaises(Conflict):
            self.lab.run(Action.FAULT)

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_compose(self):
        state = self.store.load()
        runtime = Compose(state.project)
        lab = Lab(self.store, runtime, state)
        self.addCleanup(
            lambda: runtime.remove(lab.state.resources) if lab.state.installed else None
        )
        lab.run(Action.INSTALL)
        self.assertEqual(lab.state.status, Status.HEALTHY)
        extended = Compose(state.project, replace(NGINX, extended=True))
        self.assertEqual(extended.probe(lab.state.resources, wait=False).status, Status.HEALTHY)
        for recipe in (replace(NGINX, memory_mb=96), replace(NGINX, processes=48)):
            with self.assertRaises(OwnershipError):
                Compose(state.project, recipe).probe(lab.state.resources, wait=False)
        lab.run(Action.FAULT)
        lab.monitor()
        self.assertEqual(lab.state.status, Status.STOPPED)
        lab.run(Action.ARM)
        lab.monitor()
        self.assertEqual(lab.state.status, Status.HEALTHY)
        lab.run(Action.REMOVE)

    @patch("nexus.ollama.http.client.HTTPConnection")
    def test_advice_is_text(self, client):
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"response":"start"}'
        self.assertEqual(diagnose(self.lab.state, "test")["report"], "start")
        response.status = 404
        with self.assertRaises(Unavailable):
            diagnose(self.lab.state, "missing")

    def test_first_install_only_arms_after_health_check(self):
        self.lab.run(Action.INSTALL_ARMED)
        self.assertTrue(self.store.load().auto)
        with self.assertRaises(Conflict):
            self.lab.run(Action.INSTALL_ARMED)
        self.runtime.create.assert_called_once_with(None)

    def test_degraded_service_keeps_manual_policy_and_preserves_attempt(self):
        self.runtime.probe.return_value = Observation(Status.DEGRADED, 8000)
        self.lab.run(Action.INSTALL_ARMED)
        self.assertFalse(self.lab.state.auto)
        self.runtime.provision.assert_not_called()
        self.runtime.start.reset_mock()
        self.lab.run(Action.ARM)
        self.lab.monitor()
        self.assertTrue(self.store.load().auto)
        self.assertFalse(self.store.load().attempted)
        self.assertEqual(self.lab.state.status, Status.DEGRADED)
        self.runtime.probe.return_value = Observation(Status.HEALTHY, 8000)
        self.lab.monitor()
        self.assertEqual(self.lab.state.status, Status.HEALTHY)
        self.assertFalse(self.lab.state.attempted)
        self.runtime.start.assert_not_called()

    def test_failed_first_probe_keeps_observation(self):
        self.runtime.probe.return_value = Observation(Status.FAILED)
        self.lab.run(Action.INSTALL_ARMED)
        self.runtime.start.reset_mock()
        self.assertFalse(self.store.load().auto)
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        self.lab.monitor()
        self.runtime.start.assert_not_called()

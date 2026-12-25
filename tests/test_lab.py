import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.application import Conflict, Lab, Runtime, Unavailable
from nexus.compose import Compose
from nexus.domain import Action, Observation, Status
from nexus.ollama import diagnose
from nexus.storage import JsonStore


class TestLab(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = JsonStore(Path(directory.name))
        self.runtime = Mock(spec=Runtime)
        self.runtime.probe.return_value = Observation(Status.HEALTHY, 8000)
        self.lab = Lab(self.store, self.runtime, self.store.load())

    def test_policy_survives_restart(self):
        self.lab.run(Action.INSTALL)
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        self.lab.monitor()
        self.runtime.start.assert_not_called()
        self.lab.run(Action.ARM)
        self.runtime.start.side_effect = Unavailable
        with self.assertRaises(Unavailable):
            self.lab.monitor()
        restored = Lab(self.store, self.runtime, self.store.load())
        restored.monitor()
        self.runtime.start.assert_called_once_with()
        self.assertTrue(restored.state.attempted)

    def test_failed_write_does_not_authorize_recovery(self):
        self.lab.run(Action.INSTALL)
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        self.lab.monitor()
        self.lab.run(Action.ARM)
        with patch.object(self.store, "save", side_effect=OSError), self.assertRaises(OSError):
            self.lab.monitor()
        self.runtime.start.assert_not_called()
        self.assertFalse(self.lab.state.attempted)

    def test_interruption_after_saving_attempt_requires_new_permission(self):
        self.lab.run(Action.INSTALL_ARMED)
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
        self.runtime.start.assert_called_once_with()
        self.assertEqual(restored.state.status, Status.HEALTHY)

    def test_changed_port_is_persisted(self):
        self.lab.run(Action.INSTALL)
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
        self.addCleanup(runtime.remove)
        lab.run(Action.INSTALL)
        self.assertEqual(lab.state.status, Status.HEALTHY)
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
        self.runtime.install.assert_called_once_with()

    def test_failed_first_probe_keeps_observation(self):
        self.runtime.probe.return_value = Observation(Status.FAILED)
        self.lab.run(Action.INSTALL_ARMED)
        self.assertFalse(self.store.load().auto)
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        self.lab.monitor()
        self.runtime.start.assert_not_called()

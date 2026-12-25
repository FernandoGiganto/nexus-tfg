import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch
from nexus import Lab, diagnose


class TestLab(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.lab = Lab(Path(directory.name))

    def test_policy(self):
        lab = self.lab
        lab.data["installed"] = True
        lab.probe = Mock(return_value="Detenido")
        lab.compose = Mock()
        lab.run("monitor")
        lab.compose.assert_not_called()
        lab.run("auto")
        lab.probe.side_effect = ["Detenido", "Operativo", "Detenido"]
        lab.run("monitor")
        lab.run("monitor")
        self.assertEqual(lab.compose.call_args_list, [call("start", "web")])
        self.assertTrue(Lab(lab.file.parent).data["attempted"])

    def test_http_failure(self):
        lab = self.lab
        lab.data.update(installed=True, auto=True)
        lab.probe = Mock(return_value="Fallo HTTP")
        lab.compose = Mock()
        lab.run("monitor")
        lab.compose.assert_not_called()

    def test_refuse(self):
        with self.assertRaises(ValueError):
            self.lab.run("fault")

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_compose(self):
        lab = self.lab
        self.addCleanup(lab.compose, "down")
        lab.run("install")
        self.assertEqual(lab.data["status"], "Operativo")
        lab.run("fault")
        lab.run("monitor")
        self.assertEqual(lab.data["status"], "Detenido")
        lab.run("auto")
        lab.run("monitor")
        self.assertEqual(lab.data["status"], "Operativo")
        lab.run("remove")

    @patch("nexus.http.client.HTTPConnection")
    def test_advice_never_executes(self, client):
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"response":"start"}'
        self.lab.compose = Mock()
        self.assertEqual(diagnose(self.lab, "test")["report"], "start")
        self.lab.compose.assert_not_called()
        response.status = 404
        with self.assertRaises(RuntimeError):
            diagnose(self.lab, "missing")

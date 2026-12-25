import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.access import Access
from nexus.accounts import Accounts
from nexus.application import Lab
from nexus.domain import Action, State
from nexus.gateway import MAX_FRAME, Gateway
from nexus.panel_process import command


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.lab = Mock(spec=Lab)
        self.lab.state = State("nexus-123456abcdef")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.gateway = Gateway(self.lab, Access(Accounts(Path(directory.name)), "link"), None)
        status, result = self.gateway.dispatch(
            b'["/api/register","Bearer link",{"name":"admin","password":"ejemplo de prueba local"}]'
        )
        self.assertEqual(status, 200)
        self.auth = "Bearer " + result["token"]

    def test_denials_have_no_effect(self):
        for frame, code in [
            (["/api/install", "Bearer link"], 401),
            (["/api/monitor", self.auth], 404),
            (["/api/reset-admin", self.auth, {"name": "admin", "password": "forbidden"}], 400),
            (["/api/install", self.auth, {"project": "other"}], 400),
            (["/api/install?image=custom", self.auth], 404),
            (["/api/diagnose", self.auth], 409),
            ([None, self.auth], 400),
            ({"path": "/api/install"}, 400),
        ]:
            with self.subTest(code=code):
                self.assertEqual(self.gateway.dispatch(json.dumps(frame).encode()), (code, {}))
        self.lab.run.assert_not_called()

    def test_transport(self):
        data = json.dumps(["/api/install", self.auth]).encode() + b"\n"
        output = BytesIO()
        self.gateway.serve(BytesIO(data), output)
        self.lab.run.assert_called_once_with(Action.INSTALL)
        self.assertEqual(json.loads(output.getvalue())[0], 200)

    def test_truncated_or_oversized_frame_terminates_channel(self):
        message = json.dumps(["/api/install", self.auth]).encode()
        for data in (message, b"x" * MAX_FRAME + b"\n" + message + b"\n"):
            with self.assertRaises(RuntimeError):
                self.gateway.serve(BytesIO(data), BytesIO())
        self.lab.run.assert_not_called()

    def test_panel_mounts_and_privileges(self):
        args = command(18787)
        mounts = [arg for arg in args if arg.startswith("--mount=")]
        self.assertEqual(len(mounts), 2)
        for target in ("web", "api.py"):
            self.assertTrue(any(m.endswith(f"dst=/app/{target},readonly") for m in mounts))
        self.assertNotIn("docker.sock", " ".join(args))
        self.assertNotIn("--privileged", args)
        self.assertIn("--cap-drop=ALL", args)
        self.assertIn("--log-driver=none", args)
        self.assertIn("--publish=127.0.0.1:18787:8787", args)
        with self.assertRaises(ValueError):
            command(0)

    @patch("nexus.gateway.diagnose")
    def test_model_output_is_not_a_command(self, diagnose):
        self.gateway.model = "test"
        diagnose.return_value = {"report": "/api/remove", "status": "Detenido"}
        reply = self.gateway.dispatch(json.dumps(["/api/diagnose", self.auth]).encode())
        self.assertEqual(reply, (200, diagnose.return_value))
        self.lab.run.assert_not_called()

    def test_read_only_and_revocation(self):
        def send(*args):
            return self.gateway.dispatch(json.dumps(args).encode())

        viewer = {"name": "lector", "password": "cuenta de prueba local"}
        self.assertEqual(send("/api/viewer", self.auth, {**viewer, "role": "admin"})[0], 400)
        self.assertEqual(send("/api/viewer", self.auth, viewer)[0], 200)
        token = "Bearer " + send("/api/login", "", viewer)[1]["token"]
        state = send("/api/state", token)[1]
        self.assertEqual(state["role"], "viewer")
        self.assertNotIn("viewers", state)
        for action in Action:
            self.assertEqual(send("/api/" + action.value, token)[0], 403)
        self.assertEqual(send("/api/viewer", token, viewer)[0], 403)
        self.assertEqual(send("/api/diagnose", token)[0], 403)
        self.assertEqual(send("/api/revoke", self.auth, {"name": "admin"})[0], 400)
        self.assertEqual(send("/api/revoke", self.auth, {"name": "lector"})[0], 200)
        self.assertEqual(send("/api/state", token)[0], 401)
        self.assertEqual(send("/api/logout", self.auth)[0], 200)
        self.assertEqual(send("/api/state", self.auth)[0], 401)
        self.lab.run.assert_not_called()

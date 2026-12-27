# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.access import Access
from nexus.accounts import Accounts
from nexus.application import FirstLogin, Lab
from nexus.domain import Action, Site, State
from nexus.gateway import MAX_FRAME, Gateway
from nexus.panel_process import command


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.lab = Mock(spec=Lab)
        self.lab.state = State("nexus-123456abcdef")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.other = Mock(spec=Lab, state=State("nexus-abcdef123456"))
        self.gateway = Gateway(
            {Site.FIRST: self.lab, Site.SECOND: self.other},
            Access(Accounts(Path(directory.name)), "link"),
            None,
        )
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
        self.assertIn("--quiet", args)
        self.assertEqual(command(18787, verbose=True), [a for a in args if a != "--quiet"])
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

    def test_strict_service_routes_and_scoped_diagnosis(self):
        def send(path, *args):
            return self.gateway.dispatch(
                json.dumps(["/api/services/" + path, self.auth, *args]).encode()
            )

        for path in [
            "unknown/remove",
            "/remove",
            "web-2/../remove",
            "web-2/remove?all",
            "web-2/logout",
            "web-2/monitor",
            "web-2/remove/",
        ]:
            self.assertEqual(send(path), (404, {}))
        self.assertEqual(send("web-2/remove", {"site": "web"}), (400, {}))
        self.other.run.assert_not_called()
        self.gateway.model = "test"
        with patch("nexus.gateway.diagnose", return_value={}) as diagnose:
            self.assertEqual(send("web-2/diagnose")[0], 200)
            diagnose.assert_called_once_with(self.other.state, "test", "Nginx")
        data = send("web-2/install")[1]
        self.assertEqual(data["project"], self.other.state.project)
        self.assertEqual([item["id"] for item in data["sites"]], ["web", "web-2"])
        self.assertNotIn(self.lab.state.project, json.dumps(data))
        self.other.run.assert_called_once_with(Action.INSTALL)
        self.lab.run.assert_not_called()

    def test_reader_scope_cannot_be_bypassed_by_old_api(self):
        def send(*args):
            return self.gateway.dispatch(json.dumps(args).encode())

        fields = {"name": "observador", "password": "ejemplo de prueba local"}
        for invalid in [None, "all", ["web"], "../web"]:
            self.assertEqual(send("/api/viewer", self.auth, {**fields, "site": invalid})[0], 400)
        self.assertEqual(send("/api/viewer", self.auth, {**fields, "site": "web-2"})[0], 200)
        auth = "Bearer " + send("/api/login", "", fields)[1]["token"]
        for path in [
            "/api/state",
            "/api/services/web/state",
            "/api/services/web-2/diagnose",
            *("/api/services/web-2/" + action.value for action in Action),
        ]:
            self.assertEqual(send(path, auth), (403, {}))
        for path in ["/api/overview", "/api/services/web-2/state"]:
            data = send(path, auth)[1]
            self.assertEqual(data["site"], "web-2")
            self.assertEqual([item["id"] for item in data["sites"]], ["web-2"])
            self.assertNotIn(self.lab.state.project, json.dumps(data))
        self.lab.run.assert_not_called()
        self.other.run.assert_not_called()

    def test_kuma_reader_gets_no_port_or_volume_key(self):
        def send(*args):
            return self.gateway.dispatch(json.dumps(args).encode())

        key = "a" * 32
        lab = Mock(spec=Lab, state=State("nexus-112233aabbcc", retained=key))
        self.gateway.labs[Site.KUMA] = lab
        data = send("/api/services/kuma/state", self.auth)[1]
        self.assertIs(data["retained"], True)
        self.assertNotIn(key, json.dumps(data))
        self.assertTrue(data["plan"]["persistent"])
        self.assertEqual(send("/api/services/kuma/install", self.auth, {"volume": "other"})[0], 400)
        lab.state = State("nexus-112233aabbcc", installed=True, port=39999)
        fields = {"name": "observador", "password": "ejemplo de prueba local"}
        self.assertEqual(send("/api/viewer", self.auth, {**fields, "site": "kuma"})[0], 200)
        auth = "Bearer " + send("/api/login", "", fields)[1]["token"]
        for path in ["/api/overview", "/api/services/kuma/state"]:
            data = send(path, auth)[1]
            self.assertIsNone(data["port"])
            self.assertEqual([item["id"] for item in data["sites"]], ["kuma"])
        for path in ["install", "remove", "auto", "diagnose"]:
            self.assertEqual(send("/api/services/kuma/" + path, auth)[0], 403)
        lab.run.assert_not_called()

    def test_initial_password_only_in_admin_install_response(self):
        def send(*args):
            return self.gateway.dispatch(json.dumps(args).encode())

        lab = Mock(spec=Lab, state=State("nexus-123456abcdef", installed=True, port=39999))
        lab.run.return_value = FirstLogin("nexus-admin", "test-only")
        self.gateway.labs[Site.GITEA] = lab
        path = "/api/services/gitea/"
        fields = {"name": "observador", "password": "ejemplo de prueba local"}
        self.assertEqual(send("/api/viewer", self.auth, {**fields, "site": "gitea"})[0], 200)
        auth = "Bearer " + send("/api/login", "", fields)[1]["token"]
        for action in ("install", "install-armed"):
            self.assertEqual(send(path + action, auth), (403, {}))
            self.assertEqual(send(path + action, self.auth, {"password": "x"}), (400, {}))
        lab.run.assert_not_called()
        self.assertEqual(
            send(path + "install", self.auth)[1]["first_login"]["password"], "test-only"
        )
        for token in (auth, self.auth):
            for route in (path + "state", "/api/overview"):
                code, data = send(route, token)
                self.assertEqual(code, 200)
                self.assertNotIn("test-only", json.dumps(data))
                if token == auth:
                    self.assertIsNone(data["port"])

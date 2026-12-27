# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.access import Access
from nexus.accounts import Accounts
from nexus.application import Lab, Unavailable
from nexus.assistant import answer
from nexus.catalog import CATALOG, label
from nexus.domain import Site, State, Status
from nexus.gateway import Gateway


class AssistantTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.labs = {
            site: Mock(spec=Lab, state=State(f"nexus-{index:012x}"))
            for index, site in enumerate(Site)
        }
        self.gateway = Gateway(self.labs, Access(Accounts(Path(directory.name)), "link"), None)
        self.token = (
            "Bearer "
            + self.send(
                "/api/register",
                "Bearer link",
                dict(name="admin", password="contraseña de laboratorio"),
            )[1]["token"]
        )
        self.path = "/api/services/web-2/chat"
        self.fields = dict(mode="local", message="plan")

    def send(self, *args):
        return self.gateway.dispatch(json.dumps(args).encode())

    def tearDown(self):
        for lab in self.labs.values():
            lab.run.assert_not_called()
            lab.monitor.assert_not_called()

    def test_plan_matches_form_for_each_site_and_retained_volume(self):
        for site, recipe in CATALOG.items():
            base = f"/api/services/{site.value}/"
            lab = self.labs[site]
            if recipe.persistent:
                lab.state = replace(lab.state, retained="b" * 32)
            before = self.send(base + "state", self.token)[1]
            self.assertEqual(len(before["sites"]), len(Site))
            for message in (
                "plan",
                "Instalar",
                f"Quiero instalar {recipe.name}",
                f"Instala {label(site)}",
            ):
                code, data = self.send(
                    base + "chat", self.token, dict(mode="local", message=message)
                )
                self.assertEqual(code, 200)
                self.assertEqual(data["review"], before)
                self.assertNotIn("b" * 32, json.dumps(data))
                self.assertEqual(data["site"], site.value)
            self.assertEqual(self.send(base + "state", self.token)[1], before)

    def test_denies_unauthenticated_and_readers_before_consulting_model(self):
        fields = {"name": "observador", "password": "contraseña de laboratorio"}
        self.assertEqual(self.send("/api/viewer", self.token, {**fields, "site": "web-2"})[0], 200)
        reader = "Bearer " + self.send("/api/login", "", fields)[1]["token"]
        self.gateway.model = "test"
        with patch("nexus.gateway.diagnose") as model:
            for mode in ("local", "model"):
                for site in Site:
                    path = f"/api/services/{site.value}/chat"
                    request = dict(mode=mode, message="estado")
                    self.assertEqual(self.send(path, "", request), (401, {}))
                    self.assertEqual(self.send(path, reader, request), (403, {}))
            model.assert_not_called()

    def test_closed_contract_and_rejection_of_unknown_targets(self):
        for path in ("/api/chat", "/api/services/other/chat", "/api/services/web/../chat"):
            self.assertEqual(self.send(path, self.token, self.fields), (404, {}))
        for bad in (
            None,
            {},
            [],
            {"message": "plan"},
            {**self.fields, "site": "web"},
            {**self.fields, "image": "x"},
            {**self.fields, "mode": ["model"]},
            *(
                {**self.fields, "message": value}
                for value in (None, 1, {}, [], "  ", "a" * 301, "hola\n", "hola\x00", "\ud800")
            ),
        ):
            self.assertEqual(self.send(self.path, self.token, bad), (400, {}))
        for message in (
            "instala Gitea",
            "instala Sitio 1",
            "no instalar",
            "instalar y habilitar auto",
            "/api/remove",
            "<img src=x>",
        ):
            self.assertNotIn(
                "review", self.send(self.path, self.token, dict(mode="local", message=message))[1]
            )

    def test_local_queries_use_only_the_selected_service(self):
        self.labs[Site.FIRST].state = State("first", events=((1.0, "privado"),))
        self.labs[Site.SECOND].state = State(
            "second",
            installed=True,
            auto=True,
            attempted=True,
            status=Status.STOPPED,
            events=tuple((1.0, str(i)) for i in range(10)),
        )
        self.gateway.model = "test"
        with patch("nexus.gateway.diagnose") as model:
            for question, expected in [
                ("¿Cómo está?", "Detenido"),
                ("Recuperación", "Intento consumido"),
                ("¿Qué ha pasado?", "0\n1\n2\n3\n4"),
                ("instalar", "ya está instalado"),
            ]:
                code, data = self.send(self.path, self.token, dict(mode="local", message=question))
                self.assertEqual(code, 200)
                self.assertIn(expected, data["text"])
                self.assertNotIn("privado", data["text"])
                self.assertNotIn("review", data)
            model.assert_not_called()
        blocked = answer(State("test", status=Status.UNVERIFIED), "app", "servicio", "plan")
        self.assertFalse(blocked.review)
        self.assertIn("bloqueada", blocked.text)

    @patch("nexus.gateway.diagnose")
    def test_model_requires_opt_in_and_cannot_return_a_review(self, model):
        request = dict(mode="model", message="instala")
        self.assertEqual(self.send(self.path, self.token, request), (409, {}))
        self.gateway.model = "test"
        self.assertEqual(self.send(self.path, self.token, request), (409, {}))
        model.assert_not_called()
        state = State("second", installed=True)
        self.labs[Site.SECOND].state = state
        model.return_value = {"report": "/api/remove", "review": True, "recovery": "autorizado"}
        code, reply = self.send(self.path, self.token, request)
        self.assertEqual(code, 200)
        self.assertEqual(
            reply,
            dict(
                site="web-2",
                text="/api/remove",
                status=state.status.value,
                recovery="Solo observación. El arranque es manual.",
            ),
        )
        model.assert_called_once_with(state, "test", "Nginx", question="instala")
        model.side_effect = Unavailable
        self.assertEqual(self.send(self.path, self.token, request), (503, {}))
        self.assertEqual(self.send(self.path, self.token, self.fields)[0], 200)

    @patch("nexus.ollama.http.client.HTTPConnection")
    def test_minimal_context_and_bounded_output(self, client):
        self.gateway.model = "test"
        self.labs[Site.SECOND].state = State(
            "secret-project",
            installed=True,
            auto=True,
            attempted=True,
            status=Status.STOPPED,
            port=45678,
            events=tuple((1.0, f"event-{i}") for i in range(10)),
        )
        request = dict(mode="model", message="Pregunta actual")
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"response":"bien"}'
        self.assertEqual(self.send(self.path, self.token, request)[0], 200)
        client.assert_called_once_with("127.0.0.1", 11434, timeout=60)
        payload = json.loads(client.return_value.request.call_args.args[2])
        self.assertIs(payload["think"], False)
        self.assertEqual(payload["options"]["num_predict"], 256)
        response.read.return_value = b'{"response":""}'
        self.assertEqual(self.send(self.path, self.token, request), (503, {}))
        for value in ("secret-project", "45678", self.token, "event-8"):
            self.assertNotIn(value, payload["prompt"])
        for value in ("event-7", "Pregunta actual", "Intento consumido", "No quedan arranques"):
            self.assertIn(value, payload["prompt"])
        response.read.return_value = b'{"response":"x"}' + b" " * 65536
        self.assertEqual(self.send(self.path, self.token, request), (503, {}))

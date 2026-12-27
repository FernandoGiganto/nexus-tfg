# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import base64
import http.client
import json
import os
import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from restore_lab import restored_copy

from nexus import gitea
from nexus.__main__ import open_labs
from nexus.application import Unavailable
from nexus.catalog import GITEA, matches
from nexus.compose import Compose
from nexus.docker_resources import docker
from nexus.domain import Action, Site, Status
from nexus.volume import DataVolume


class GiteaTests(unittest.TestCase):
    def test_closed_template(self):
        template = json.loads(Compose("nexus-123456abcdef", GITEA).template("a" * 32))
        service = template["services"]["web"]
        self.assertRegex(service["image"], r"rootless@sha256:[a-f0-9]{64}$")
        self.assertEqual(service["ports"], ["127.0.0.1::3000"])
        self.assertTrue(service["read_only"])
        self.assertEqual(service["user"], "1000:1000")
        self.assertEqual(service["cap_drop"], ["ALL"])
        self.assertEqual(
            service["volumes"], [dict(type="volume", source="data", target="/var/lib/gitea")]
        )
        env = service["environment"]
        for key in (
            "security__INSTALL_LOCK",
            "service__DISABLE_REGISTRATION",
            "service__REQUIRE_SIGNIN_VIEW",
            "server__DISABLE_SSH",
            "repository__FORCE_PRIVATE",
        ):
            self.assertEqual(env["GITEA__" + key], "true")
        self.assertEqual(env["GITEA__actions__ENABLED"], "false")
        self.assertNotIn("GITEA__security__SECRET_KEY", env)

    def test_requires_database_and_cache(self):
        ok = [{"status": "pass"}]
        checks = {"database:ping": ok, "cache:ping": ok}

        def healthy(value):
            return matches(GITEA, "project", json.dumps(value).encode())

        self.assertTrue(healthy(dict(status="pass", checks=checks)))
        self.assertFalse(healthy(dict(status="fail", checks=checks)))
        for key in checks:
            for bad in (None, {}, [], [1], ok + [{"status": "fail"}]):
                self.assertFalse(healthy(dict(status="pass", checks={**checks, key: bad})))

    @patch("nexus.gitea.docker")
    def test_credentials_fail_closed(self, run):
        password = "x" * 32
        line = f"generated random password is '{password}'"
        for result in ("", password, line + "\n" + line, line[:-2] + "'"):
            run.return_value = result
            with self.assertRaises(Unavailable):
                gitea.provision("id")
        run.return_value = line
        login = gitea.provision("id")
        self.assertNotIn(password, repr(login))
        self.assertEqual(login.password, password)
        self.assertIn("--must-change-password=true", run.call_args.args)
        self.assertNotIn(password, str(run.call_args))

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_private_history_after_recovery_and_reinstallation(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        lab = open_labs(root, create=True)[Site.GITEA]
        volume = DataVolume(lab.state.project, GITEA.data_path)

        def cleanup():
            if lab.state.installed:
                lab.run(Action.REMOVE)
            if lab.state.retained:
                volume.verify(lab.state.retained, None)
                docker("volume", "rm", volume.name)

        self.addCleanup(cleanup)
        login = lab.run(Action.INSTALL_ARMED)
        first = lab.state.resources
        self.assertEqual(lab.state.status, Status.HEALTHY)
        self.assertEqual(login.username, gitea.ADMIN)
        self.assertFalse(login.password in (root / "state-gitea.json").read_text())

        # Cuenta sin privilegios para probar la API sin eludir el cambio del administrador.
        result = docker(
            "container",
            "exec",
            first.container,
            "gitea",
            "-c",
            gitea.CONFIG,
            "admin",
            "user",
            "create",
            "--username",
            "tester",
            "--email",
            "tester@example.invalid",
            "--random-password",
            "--random-password-length",
            "32",
            "--must-change-password=false",
        )
        password = re.search(r"^generated random password is '([!-~]{32})'$", result, re.M)[1]
        auth = base64.b64encode(("tester:" + password).encode()).decode()

        def api(path, body=None, anonymous=False, *, port=None):
            conn = http.client.HTTPConnection("127.0.0.1", port or lab.state.port, timeout=10)
            try:
                headers = {"Content-Type": "application/json"}
                if not anonymous:
                    headers["Authorization"] = "Basic " + auth
                conn.request(
                    "GET" if body is None else "POST",
                    "/api/v1/" + path,
                    None if body is None else json.dumps(body),
                    headers,
                )
                response = conn.getresponse()
                if anonymous:
                    self.assertIn(response.status, (401, 403, 404))
                    return
                self.assertEqual(response.status, 200 if body is None else 201, path)
                return json.loads(response.read())
            finally:
                conn.close()

        repo = api(
            "user/repos", dict(name="lab", private=True, auto_init=True, default_branch="main")
        )
        self.assertTrue(repo["private"])
        path = "repos/tester/lab/"
        proof = b"NEXUS\n"
        api(
            path + "contents/proof.txt",
            dict(content=base64.b64encode(proof).decode(), message="Prueba", branch="main"),
        )

        def history(port=None):
            api(path + "commits", anonymous=True, port=port)
            data = api(path + "contents/proof.txt", port=port)
            self.assertEqual(base64.b64decode(data["content"]), proof)
            return [entry["sha"] for entry in api(path + "commits", port=port)]

        commits = history()
        self.assertEqual(len(commits), 2)
        lab.run(Action.FAULT)
        lab.monitor()
        self.assertTrue(lab.state.attempted)
        self.assertEqual(lab.state.status, Status.HEALTHY)
        self.assertEqual(history(), commits)
        lab.run(Action.REMOVE)
        lab = open_labs(root, create=False)[Site.GITEA]
        self.assertIsNone(lab.run(Action.INSTALL))
        self.assertEqual(lab.state.status, Status.HEALTHY)
        extended = Compose(lab.state.project, replace(GITEA, extended=True))
        self.assertEqual(extended.probe(lab.state.resources, wait=False).status, Status.HEALTHY)
        second = lab.state.resources
        self.assertNotEqual(first.container, second.container)
        self.assertNotEqual(first.instance, second.instance)
        self.assertEqual(first.volume, second.volume)
        self.assertEqual(history(), commits)
        lab.run(Action.REMOVE)
        with restored_copy(self, root, Site.GITEA) as restored:
            self.assertEqual(history(restored.state.port), commits)

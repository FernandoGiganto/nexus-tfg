# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import http.client
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from nexus import api, tailnet
from nexus.application import Unavailable
from nexus.docker_resources import docker
from nexus.panel_process import IMAGE, command
from nexus.storage import locked_directory, write_private
from nexus.tailnet import Identity, Remote, connection, create_command

CID = "b" * 64
HOST = "nexus-1234.example.ts.net"
NODE = Identity(HOST, "n123")
RUNNING = json.dumps({"BackendState": "Running", "Self": {"DNSName": HOST + ".", "ID": NODE.node}})
SERVE = {
    "TCP": {"443": {"HTTPS": True}},
    "Web": {f"{HOST}:443": {"Handlers": {"/": {"Proxy": tailnet.TARGET}}}},
}


class TailnetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.file = self.directory / "remote.json"

    @contextmanager
    def terminal(self, answer="s", mode="auto"):
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", return_value=answer) as prompt,
            patch("builtins.print"),
            patch.dict(os.environ, NEXUS_REMOTE=mode),
        ):
            yield prompt

    def open(self, first=True, service=False):
        return connection(self.directory, 18787, first=first, service=service)

    @patch("nexus.tailnet.docker")
    def test_local_default_cancel_and_existing_installations_have_no_side_effects(self, run):
        with self.terminal(answer="") as prompt, self.open() as remote:
            self.assertIsNone(remote)
            prompt.assert_called_once()
        with self.terminal() as prompt, self.open(first=False) as remote:
            self.assertIsNone(remote)
            prompt.assert_not_called()
        with self.terminal() as prompt, self.open(service=True) as remote:
            self.assertIsNone(remote)
            prompt.assert_not_called()
        self.assertEqual(list(self.directory.iterdir()), [])
        run.assert_not_called()

    @patch("nexus.tailnet._interactive")
    @patch("nexus.tailnet.docker")
    def test_setup_explains_approval_and_never_requests_funnel(self, run, interactive):
        run.side_effect = [
            CID,
            CID,
            '{"BackendState":"NeedsLogin"}',
            RUNNING,
            "{}",
            json.dumps(SERVE),
            CID,
        ]
        with self.terminal(mode="tailscale"), patch("builtins.print") as output, self.open():
            messages = " ".join(call.args[0] for call in output.call_args_list)
            hostname = next(
                arg.split("=")[1]
                for arg in interactive.call_args_list[0].args
                if arg.startswith("--hostname=")
            )
            self.assertIn(hostname, messages)
            self.assertIn("4 minutos", messages)
            self.assertIn("Needs approval", messages)
            self.assertIn("Funnel desactivado", messages)
            self.assertNotIn("funnel", str(interactive.call_args_list))

    @patch("nexus.tailnet._interactive")
    @patch("nexus.tailnet.docker")
    def test_authorize_verify_persist_and_disable(self, run, interactive):
        run.side_effect = [
            CID,
            CID,
            '{"BackendState":"NeedsLogin"}',
            RUNNING,
            "{}",
            json.dumps(SERVE),
            CID,
            CID,
            CID,
            RUNNING,
            json.dumps(SERVE),
            CID,
        ]
        with self.terminal(mode="tailscale"), self.open(first=False) as remote:
            self.assertEqual(remote, Remote(CID, NODE))
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(self.file.read_text()), {"host": HOST, "node": NODE.node})
        self.assertEqual(run.call_args.args, ("rm", "--force", CID))
        self.assertEqual(interactive.call_count, 2)
        self.assertIn("--accept-dns=false", interactive.call_args_list[0].args)
        self.assertIn("--accept-routes=false", interactive.call_args_list[0].args)
        self.assertEqual(
            interactive.call_args.args, (CID, "serve", "--bg", "--https=443", tailnet.TARGET)
        )
        with self.terminal() as prompt, self.open(first=False, service=True) as remote:
            self.assertEqual(remote, Remote(CID, NODE))
            prompt.assert_not_called()
        self.assertEqual(interactive.call_count, 2)
        run.side_effect = [
            CID,
            CID,
            '{"BackendState":"NeedsLogin"}',
            RUNNING,
            json.dumps(SERVE),
            CID,
        ]
        with self.terminal(mode="tailscale"), self.open(first=False) as remote:
            self.assertEqual(remote, Remote(CID, NODE))
            self.assertIn("--hostname=nexus-1234", interactive.call_args.args)
        run.reset_mock()
        with self.terminal(mode="local"), self.open(first=False) as remote:
            self.assertIsNone(remote)
        self.assertFalse(self.file.exists())
        self.assertTrue((self.directory / "tailscale").is_dir())
        run.assert_not_called()

    @patch("nexus.tailnet.docker")
    def test_foreign_configuration_and_funnel_never_reach_panel(self, run):
        for config in [
            dict(SERVE, AllowFunnel={HOST + ":443": True}),
            dict(SERVE, Web={}),
            {"unexpected": True},
        ]:
            run.side_effect = [CID, CID, RUNNING, json.dumps(config), CID]
            with self.terminal(), self.assertLogs(level="WARNING"), self.open() as remote:
                self.assertIsNone(remote)
            self.assertFalse(self.file.exists())
            self.assertEqual(run.call_args.args, ("rm", "--force", CID))

    @patch("nexus.tailnet.docker")
    def test_changed_identity_or_connection_failure_does_not_replace_registration(self, run):
        (self.directory / "tailscale").mkdir(mode=0o700)
        write_private(self.file, {"host": HOST, "node": "another"})
        for failure in (RUNNING, "invalid", "null"):
            run.side_effect = [CID, CID, failure, CID]
            with self.assertLogs(level="WARNING"), self.open(first=False, service=True) as remote:
                self.assertIsNone(remote)
            self.assertEqual(json.loads(self.file.read_text())["node"], "another")
            self.assertEqual(run.call_args.args, ("rm", "--force", CID))

    @patch("nexus.tailnet.docker")
    def test_abort_during_setup_removes_only_created_container(self, run):
        run.side_effect = [CID, CID, KeyboardInterrupt, CID]
        with self.terminal(), self.assertRaises(KeyboardInterrupt), self.open():
            self.fail()
        self.assertEqual(run.call_args.args, ("rm", "--force", CID))
        self.assertFalse(self.file.exists())

    @patch("nexus.tailnet.docker")
    def test_unavailable_image_and_symlinks_do_not_grant_remote_access(self, run):
        run.side_effect = Unavailable
        with self.terminal(), self.assertLogs(level="WARNING"), self.open() as remote:
            self.assertIsNone(remote)
        self.assertFalse(self.file.exists())
        self.file.symlink_to(self.directory / "accounts.json")
        with self.assertRaises(PermissionError), locked_directory(self.directory, create=False):
            self.fail()

    def test_failed_disable_aborts_before_startup(self):
        write_private(self.file, {"host": HOST, "node": NODE.node})
        with (
            self.terminal(mode="local"),
            patch.object(Path, "unlink", side_effect=PermissionError),
            self.assertRaisesRegex(SystemExit, "desactivar"),
            self.open(first=False),
        ):
            self.fail()
        self.assertTrue(self.file.exists())

    def test_private_namespace_and_isolated_credentials(self):
        for host in ("host.local", "space.ts.net", "foo.bar.ts.net:443", HOST + "/x", "a..ts.net"):
            with self.assertRaises(ValueError):
                Identity(host, NODE.node)
        args = create_command(self.directory, 18787)
        self.assertIn("--publish=127.0.0.1:18787:8787", args)
        self.assertIn("--tun=userspace-networking", args)
        self.assertIn("--cap-drop=ALL", args)
        self.assertIn("--read-only", args)
        self.assertNotIn("docker.sock", " ".join(args))
        self.assertRegex(tailnet.IMAGE, r"@sha256:[0-9a-f]{64}$")
        panel = command(18787, remote=Remote(CID, NODE))
        self.assertIn("--network=container:" + CID, panel)
        self.assertFalse(any(arg.startswith("--publish") for arg in panel))
        self.assertNotIn(str(self.directory), " ".join(panel))
        with self.assertRaises(ValueError):
            create_command(Path("/tmp/bad,dst=/var"), 8787)

    def test_private_listener_enforces_unique_https_origin_and_local_registration(self):
        def ephemeral(address, handler):
            self.assertEqual(address, ("127.0.0.1", 443))
            return ThreadingHTTPServer(("127.0.0.1", 0), handler)

        with patch.object(api, "ThreadingHTTPServer", ephemeral):
            server = api.panel(18787, HOST)
            self.addCleanup(server.server_close)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)

            def request(path, host=HOST, origin="https://" + HOST, duplicate=False):
                client = http.client.HTTPConnection(*server.server_address, timeout=3)
                try:
                    client.putrequest("POST", path, skip_host=True)
                    client.putheader("Host", host)
                    client.putheader("Origin", origin)
                    if duplicate:
                        client.putheader("Origin", origin)
                    client.endheaders()
                    return client.getresponse().status
                finally:
                    client.close()

            with patch.object(api, "forward", return_value=(401, b"{}")) as dispatch:
                self.assertEqual(request("/api/register"), 403)
                self.assertEqual(request("/api/state", host="127.0.0.1:18787"), 403)
                self.assertEqual(request("/api/state", origin="http://" + HOST), 403)
                self.assertEqual(request("/api/state", duplicate=True), 403)
                dispatch.assert_not_called()
                self.assertEqual(request("/api/state"), 401)

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_real_userspace_daemon_and_panel_without_external_network(self):
        # Se conserva el aislamiento de ambos contenedores y se retira la salida a Internet.
        args = create_command(self.directory, 18787)
        args[args.index("--network=bridge")] = "--network=none"
        args.remove("--publish=127.0.0.1:18787:8787")
        cid = docker(*args)
        remote = Remote(cid, NODE)
        self.addCleanup(tailnet._remove, cid)
        self.assertEqual(docker("start", cid), cid)
        for _ in range(25):
            try:
                status = json.loads(
                    docker("exec", cid, "tailscale", "--socket=/tmp/ts.sock", "status", "--json")
                )
                if status["BackendState"] == "NeedsLogin":
                    break
            except Unavailable:
                pass
            time.sleep(0.2)
        else:
            self.fail("El nodo aislado no llegó a la fase de alta")
        with subprocess.Popen(
            command(18787, remote=remote), stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as process:
            try:
                self.assertEqual(process.stdout.readline(32), b"ready\n")
                # Cliente dentro de la red aislada. La prueba no crea certificados ni une el nodo.
                script = """
import http.client
for port,host,expected in [(8787,'127.0.0.1:18787',403),(443,'127.0.0.1:18787',403),(443,'nexus-1234.example.ts.net',200)]:
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
    conn.request('GET','/',headers={'Host':host})
    assert conn.getresponse().status==expected
    conn.close()
conn=http.client.HTTPConnection('127.0.0.1',8787,timeout=3)
conn.request('POST','/api/register',headers={'Host':'127.0.0.1:18787','Origin':'http://127.0.0.1:18787'})
assert conn.getresponse().status==403
conn.close()
"""
                docker(
                    "run",
                    "--rm",
                    "--network=container:" + cid,
                    "--cap-drop=ALL",
                    "--read-only",
                    "--security-opt=no-new-privileges:true",
                    "--user=65532:65532",
                    IMAGE,
                    "python",
                    "-BI",
                    "-c",
                    script,
                )
            finally:
                process.terminate()
                process.wait(timeout=15)

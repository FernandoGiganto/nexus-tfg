# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from nexus import backup
from nexus.access import Access
from nexus.accounts import Accounts
from nexus.application import Conflict, Lab, OwnershipError, Unavailable
from nexus.backup_agent import MAX_COPIES
from nexus.domain import Observation, Resources, Site, State, Status
from nexus.gateway import Gateway
from nexus.registry import Registry

RESOURCES = Resources("a" * 64, "b" * 64, "c" * 32, "d" * 32)
ACTIVE = State(
    "nexus-123456789abc", installed=True, auto=True, status=Status.HEALTHY, resources=RESOURCES
)
COPIES = "services/kuma/copies"


class PauseTests(unittest.TestCase):
    def setUp(self):
        self.runtime = Mock()
        self.runtime.probe.side_effect = [
            Observation(status)
            for status in (Status.HEALTHY, Status.STOPPED, Status.STOPPED, Status.HEALTHY)
        ]
        self.lab = Lab(Mock(), self.runtime, ACTIVE)

    def test_consumed_permission_stays_consumed(self):
        state = replace(ACTIVE, attempted=True)
        lab = Lab(Mock(), self.runtime, state)

        def capture(key, container):
            self.assertFalse(lab.state.auto)
            self.assertEqual(lab.state.status, Status.STOPPED)
            self.assertEqual((key, container), (RESOURCES.volume, RESOURCES.container))
            return "copy"

        self.assertEqual(lab.backup(state, capture), "copy")
        self.assertTrue(lab.state.auto and lab.state.attempted)
        self.runtime.stop.assert_called_once_with(RESOURCES)
        self.runtime.start.assert_called_once_with(RESOURCES)
        self.runtime.probe.assert_called_with(RESOURCES, wait=True)

    def test_failed_write_recovers_original_without_spending_permission(self):
        with self.assertRaises(OSError):
            self.lab.backup(ACTIVE, Mock(side_effect=OSError))
        self.runtime.start.assert_called_once_with(RESOURCES)
        self.assertTrue(self.lab.state.auto)
        self.assertFalse(self.lab.state.attempted)
        self.assertEqual(self.lab.state.status, Status.HEALTHY)

    def test_unverified_owner_prevents_restart(self):
        with self.assertRaises(OwnershipError):
            self.lab.backup(ACTIVE, Mock(side_effect=OwnershipError))
        self.runtime.start.assert_not_called()
        self.assertFalse(self.lab.state.auto)
        self.assertEqual(self.lab.state.status, Status.UNVERIFIED)

    def test_failed_restart_keeps_observation(self):
        self.runtime.start.side_effect = Unavailable
        with self.assertRaises(Unavailable):
            self.lab.backup(ACTIVE, Mock(return_value="copy"))
        self.assertFalse(self.lab.state.auto)

    def test_stopped_instance_is_not_started(self):
        self.runtime.probe.side_effect = [Observation(Status.STOPPED)]
        state = replace(ACTIVE, auto=False, status=Status.STOPPED)
        Lab(Mock(), self.runtime, state).backup(state, Mock(return_value="copy"))
        self.runtime.stop.assert_not_called()
        self.runtime.start.assert_not_called()

    def test_changed_observation_blocks_pause(self):
        self.runtime.probe.side_effect = [Observation(Status.FAILED)]
        capture = Mock()
        with self.assertRaises(Conflict):
            self.lab.backup(ACTIVE, capture)
        capture.assert_not_called()
        self.runtime.stop.assert_not_called()


class PanelCopies(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = Registry(self.root, create=True)
        self.lab = Lab(Mock(), Mock(), State(ACTIVE.project, retained=RESOURCES.volume))
        self.registry.labs[Site.KUMA] = self.lab
        self.access = Access(Accounts(self.root), "link")
        self.gateway = Gateway(self.registry.labs, self.access, "codex", registry=self.registry)
        self.agent = self.gateway.backups
        self.addCleanup(self.agent.wait)
        self.admin = "Bearer " + self.access.register("Bearer link", "admin", "a" * 24)

    def send(self, path, fields=None, auth=None):
        frame = ["/api/" + path, self.admin if auth is None else auth]
        if fields is not None:
            frame.append(fields)
        return self.gateway.dispatch(json.dumps(frame).encode())

    def plan(self, **fields):
        code, result = self.send(COPIES, fields or dict(operation="create"))
        self.assertEqual(code, 200)
        return dict(confirm=result["token"])

    def test_admin_only_and_persistent_only(self):
        self.send("viewer", dict(name="ana", password="x" * 24, site="kuma"))
        viewer = "Bearer " + self.access.login("ana", "x" * 24)
        self.assertNotIn("copies", self.send("overview", auth=viewer)[1])
        fields = dict(operation="create")
        self.assertEqual(self.send(COPIES, fields, "")[0], 401)
        self.assertEqual(self.send(COPIES, fields, viewer)[0], 403)
        self.assertEqual(self.send("services/web/copies", fields)[0], 409)
        self.assertEqual(self.send("services/gitea/copies", fields)[0], 409)
        self.assertEqual(self.send(COPIES, dict(fields, command="unexpected"))[0], 400)
        self.assertIsNone(self.agent.pending)

    def test_authorization_bound_to_session_service_deadline_and_state(self):
        confirmation = self.plan()
        self.assertEqual(self.send("services/gitea/copies", confirmation)[0], 409)
        self.assertEqual(self.send(COPIES, dict(confirmation, name="Otro"))[0], 400)
        self.admin = "Bearer " + self.access.login("admin", "a" * 24)
        self.assertEqual(self.send(COPIES, confirmation)[0], 409)
        confirmation = self.plan()
        with patch("nexus.backup_agent.time.monotonic", return_value=self.agent.pending.deadline):
            self.assertEqual(self.send(COPIES, confirmation)[0], 409)
        newer = self.plan()
        self.assertEqual(self.send(COPIES, confirmation)[0], 409)
        self.registry.labs[Site.KUMA] = Lab(Mock(), Mock(), replace(self.lab.state))
        self.assertEqual(self.send(COPIES, newer)[0], 409)
        self.assertIsNone(self.agent.worker)

    def test_background_job_is_exclusive_and_cannot_replay(self):
        started, finish = threading.Event(), threading.Event()

        def copy(*args):
            started.set()
            finish.wait(5)
            return "copy"

        with patch("nexus.backup.capture", side_effect=copy) as capture:
            confirmation = self.plan()
            capture.assert_not_called()
            self.assertEqual(self.send(COPIES, confirmation)[0], 202)
            try:
                self.assertTrue(started.wait(2))
                self.assertTrue(self.send("services/kuma/state")[1]["copies"]["running"])
                self.assertEqual(self.send("services/kuma/install")[0], 409)
                self.assertEqual(self.send("profiles", {})[0], 409)
                self.assertEqual(self.send("services/web/state")[0], 200)
                self.assertEqual(self.send(COPIES, confirmation)[0], 409)
            finally:
                finish.set()
                self.agent.wait()
            self.assertEqual(self.send(COPIES, confirmation)[0], 409)
            capture.assert_called_once_with(self.registry, Site.KUMA, RESOURCES.volume, None)

    def test_local_and_codex_chat_only_propose(self):
        self.registry.labs[Site.KUMA] = Lab(Mock(), Mock(), ACTIVE)
        path = "services/kuma/chat"
        for message, intent in (
            ("Crea una copia de Uptime Kuma", "create"),
            ("Copias", "list"),
            ("Restaura la última copia", "restore"),
        ):
            self.assertEqual(
                self.send(path, dict(mode="local", message=message))[1]["copies"], intent
            )
        with patch("nexus.agents.codex.generate") as generate:
            fields = dict(mode="model", message="Haz una copia")
            generate.return_value = '{"intent":"create"}'
            self.assertEqual(self.send(path, fields)[1]["copies"], "create")
            self.assertNotIn(RESOURCES.volume, generate.call_args.args[0])
            self.assertNotIn(self.admin, generate.call_args.args[0])
            for output in ('{"intent":"delete"}', '{"intent":"restore","id":"otro"}'):
                generate.return_value = output
                self.assertEqual(self.send(path, fields)[0], 503)
        self.assertIsNone(self.agent.pending)
        self.assertIsNone(self.agent.worker)

    def test_manifest_scope_names_and_explicit_deletion(self):
        with patch(
            "nexus.backup._run",
            side_effect=lambda v, k, a, stream: (stream.write(b"prueba"), stream.flush()),
        ):
            key = backup.create(self.registry, Site.KUMA)
        copies = self.send("services/kuma/state")[1]["copies"]
        self.assertEqual(set(copies["items"][0]), {"id", "created", "size"})
        fields = dict(operation="restore", id=key)
        self.assertEqual(self.send("services/gitea/copies", fields)[0], 409)
        confirmation = self.plan(**fields)
        for name in ("../otro", "Uptime Kuma", ""):
            self.assertEqual(self.send(COPIES, dict(confirmation, name=name))[0], 400)
        newer = self.plan(operation="delete", id=key)
        self.assertEqual(self.send(COPIES, dict(confirmation, name="Destino"))[0], 409)
        self.assertTrue(backup.inventory(self.registry, Site.KUMA))
        self.assertEqual(self.send(COPIES, newer)[0], 202)
        self.agent.wait()
        self.assertFalse(backup.inventory(self.registry, Site.KUMA))
        self.assertEqual(self.lab.state.retained, RESOURCES.volume)

    def test_limit_and_unreadable_directory_leave_panel_available(self):
        with patch(
            "nexus.backup.inventory", return_value=[backup.Copy("a" * 32, 42, 12)] * MAX_COPIES
        ):
            self.assertEqual(self.send(COPIES, dict(operation="create"))[0], 409)
        (self.root / "backups").symlink_to(self.root)
        code, data = self.send("services/kuma/state")
        self.assertEqual(code, 200)
        self.assertIn("error", data["copies"]["result"])
        self.assertEqual(self.send(COPIES, dict(operation="create"))[0], 503)

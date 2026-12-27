# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import os
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.application import Lab, OwnershipError, Runtime
from nexus.compose import IMAGE, Compose
from nexus.docker_resources import INSTANCE, PROJECT, Inventory, docker
from nexus.domain import Action, Observation, Resources, Status
from nexus.link import link
from nexus.storage import JsonStore

IDS = Resources("a" * 64, "b" * 64, "c" * 32)


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.store = JsonStore(self.directory)
        (self.directory / "lock").touch()
        self.initial = self.store.load()
        self.compose = Compose(self.initial.project)
        self.runtime = Mock(spec=Runtime)
        self.runtime.create.return_value = IDS
        self.runtime.probe.return_value = Observation(Status.HEALTHY, 8000)

    def test_persist_before_first_start(self):
        def check(resources):
            self.assertEqual(resources, self.store.load().resources)
            self.assertFalse(self.store.load().auto)

        self.runtime.start.side_effect = check
        lab = Lab(self.store, self.runtime, self.initial)
        lab.run(Action.INSTALL_ARMED)
        self.runtime.start.assert_called_once_with(IDS)
        self.assertTrue(self.store.load().auto)
        lab.run(Action.REMOVE)
        self.assertIsNone(self.store.load().resources)

    def test_failed_identity_write_does_not_start(self):
        lab = Lab(self.store, self.runtime, self.initial)
        with (
            patch.object(self.store, "save", side_effect=[None, OSError]),
            self.assertRaises(OSError),
        ):
            lab.run(Action.INSTALL_ARMED)
        self.runtime.start.assert_not_called()
        self.assertFalse(lab.state.installed)

    def test_mismatch_disarms_monitor_and_hides_port(self):
        lab = Lab(self.store, self.runtime, self.initial)
        lab.run(Action.INSTALL_ARMED)
        self.runtime.start.reset_mock()
        self.runtime.probe.side_effect = OwnershipError
        lab.monitor()
        blocked = self.store.load()
        self.assertEqual(blocked.status, Status.UNVERIFIED)
        self.assertIsNone(blocked.port)
        self.assertFalse(blocked.auto)
        self.assertFalse(blocked.attempted)
        for action in (Action.ARM, Action.START, Action.FAULT):
            with self.assertRaises(OwnershipError):
                lab.run(action)
        self.runtime.probe.side_effect = None
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        lab.monitor()
        self.runtime.start.assert_not_called()
        self.runtime.stop.assert_not_called()
        self.assertFalse(self.store.load().auto)

    def test_invalid_identifiers_are_rejected_on_load(self):
        record = asdict(replace(self.initial, installed=True, resources=IDS))
        for key, value in (
            ("container", "a" * 12),
            ("network", "-v"),
            ("instance", 7),
            ("instance", ""),
        ):
            with self.subTest(field=key), self.assertRaises(ValueError):
                bad = dict(record["resources"], **{key: value})
                self.store.file.write_text(json.dumps({**record, "resources": bad}))
                self.store.load()

    def test_change_between_probe_and_start_does_not_restore_attempt(self):
        lab = Lab(self.store, self.runtime, self.initial)
        lab.run(Action.INSTALL_ARMED)
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        self.runtime.start.side_effect = OwnershipError
        lab.monitor()
        state = self.store.load()
        self.assertEqual(state.status, Status.UNVERIFIED)
        self.assertTrue(state.attempted)
        self.assertFalse(state.auto)

    def test_network_replacement_cannot_be_removed_after_container_disappears(self):
        with (
            patch.object(Inventory, "container", return_value=None),
            patch.object(Inventory, "members", side_effect=[[], ["d" * 64], ["d" * 64]]),
            patch("nexus.compose.docker") as run,
        ):
            with self.assertRaises(OwnershipError):
                self.compose.remove(IDS)
            run.assert_not_called()

    def test_unbound_state_needs_explicit_confirmation_and_second_check(self):
        previous = asdict(replace(self.initial, installed=True, status=Status.STOPPED, auto=True))
        del previous["resources"]
        self.store.file.write_text(json.dumps(previous))
        original = self.store.file.read_bytes()
        lab = Lab(self.store, self.runtime, self.store.load())
        lab.monitor()
        with self.assertRaises(OwnershipError):
            lab.run(Action.REMOVE)
        self.assertEqual(self.runtime.mock_calls, [])
        legacy = replace(IDS, instance=None)
        with (
            patch("builtins.print"),
            patch("builtins.input", side_effect=["n", "a" * 12, "a" * 12]),
            patch.object(
                Compose,
                "legacy_candidate",
                side_effect=[legacy, legacy, replace(legacy, network="f" * 64), legacy, legacy],
            ),
        ):
            with self.assertRaises(SystemExit):
                link(self.directory)
            with self.assertRaises(OwnershipError):
                link(self.directory)
            self.assertEqual(self.store.file.read_bytes(), original)
            link(self.directory)
        state = self.store.load()
        self.assertEqual(state.resources, legacy)
        self.assertFalse(state.auto)
        self.assertEqual(state.status, Status.VERIFYING)

    def test_existing_or_replaced_container_never_receives_commands(self):
        with (
            patch.object(Inventory, "members", return_value=["d" * 64]),
            patch("nexus.compose.docker") as run,
        ):
            with self.assertRaises(OwnershipError):
                self.compose.create()
            for operation in (self.compose.start, self.compose.stop, self.compose.remove):
                with self.assertRaises(OwnershipError):
                    operation(IDS)
            run.assert_not_called()

    def test_wrong_network_or_instance_never_receives_commands(self):
        labels = {
            PROJECT: self.initial.project,
            INSTANCE: IDS.instance,
            "com.docker.compose.network": "default",
        }
        net = {
            "Name": self.compose.inventory.network,
            "Driver": "bridge",
            "Labels": labels,
            "Containers": {},
        }
        for change in (
            {"Labels": {**labels, INSTANCE: "e" * 32}},
            {"Containers": {"f" * 64: {}}},
            {"Name": "unrelated"},
            {"Labels": {}},
            {"Driver": "host"},
        ):
            with (
                self.subTest(change=change),
                patch.object(Inventory, "members", side_effect=[[IDS.container], [IDS.network]]),
                patch("nexus.docker_resources.inspect", return_value={**net, **change}),
                patch("nexus.compose.docker") as run,
            ):
                with self.assertRaises(OwnershipError):
                    self.compose.remove(IDS)
                run.assert_not_called()

    def test_malformed_inspection_blocks_http_probe(self):
        with (
            patch.object(Inventory, "container", return_value={"Config.Image": "other"}),
            patch("nexus.compose.http.client.HTTPConnection") as http,
        ):
            with self.assertRaises(OwnershipError):
                self.compose.probe(IDS, wait=False)
            http.assert_not_called()

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_foreign_endpoint_blocks_real_interventions(self):
        lab = Lab(self.store, self.compose, self.initial)
        lab.run(Action.INSTALL_ARMED)
        ids = lab.state.resources
        self.addCleanup(self.compose.remove, ids)
        with self.assertRaises(OwnershipError):
            self.compose.create()
        other = docker(
            "container",
            "run",
            "-d",
            "--rm",
            "--network",
            ids.network,
            "--user",
            "101:101",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--memory=16m",
            "--pids-limit=8",
            "--entrypoint",
            "sleep",
            IMAGE,
            "180",
        )
        try:
            lab.monitor()
            self.assertEqual(lab.state.status, Status.UNVERIFIED)
            self.assertFalse(lab.state.auto)
            for action in (Action.FAULT, Action.REMOVE, Action.ARM):
                with self.assertRaises(OwnershipError):
                    lab.run(action)
            for identifier in (other, ids.container):
                self.assertEqual(
                    docker("container", "inspect", "--format", "{{.State.Status}}", identifier),
                    "running",
                )
        finally:
            docker("container", "rm", "-f", other)
        lab.monitor()
        self.assertEqual(lab.state.status, Status.HEALTHY)
        self.assertFalse(lab.state.auto)

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_link_previous_template_in_observation(self):
        self.compose.inventory.check_empty()
        docker(
            "compose",
            "-p",
            self.initial.project,
            "-f",
            "-",
            "create",
            "--no-recreate",
            "web",
            template=self.compose.template(None),
        )
        ids = self.compose.legacy_candidate()
        self.addCleanup(self.compose.remove, ids)
        self.store.save(replace(self.initial, installed=True, auto=True))
        with patch("builtins.input", return_value=ids.container[:12]), patch("builtins.print"):
            link(self.directory)
        lab = Lab(self.store, self.compose, self.store.load())
        self.assertFalse(lab.state.auto)
        lab.run(Action.START)
        self.assertEqual(lab.state.status, Status.HEALTHY)

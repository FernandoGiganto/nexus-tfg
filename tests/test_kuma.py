# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import os
import secrets
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from restore_lab import restored_copy

from nexus.__main__ import open_labs
from nexus.application import OwnershipError
from nexus.catalog import KUMA, NGINX, matches
from nexus.compose import Compose
from nexus.docker_resources import PROJECT, docker
from nexus.domain import Action, Site, Status
from nexus.storage import JsonStore
from nexus.volume import VOLUME_KEY, DataVolume

PROJECT_ID = "nexus-123456abcdef"
KEY = "a" * 32


class KumaTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.volume = DataVolume(PROJECT_ID, KUMA.data_path)

    def test_fixed_template(self):
        template = json.loads(Compose(PROJECT_ID, KUMA).template(KEY))
        service = template["services"]["web"]
        self.assertRegex(service["image"], r"slim-rootless@sha256:[a-f0-9]{64}$")
        self.assertEqual(service["ports"], ["127.0.0.1::3001"])
        self.assertTrue(service["read_only"])
        self.assertEqual(service["user"], "1000:1000")
        self.assertEqual(service["cap_drop"], ["ALL"])
        self.assertEqual(service["environment"], {"UPTIME_KUMA_DB_TYPE": "sqlite"})
        self.assertEqual(
            service["volumes"], [dict(type="volume", source="data", target="/app/data")]
        )
        self.assertEqual(template["volumes"], {"data": dict(external=True, name=self.volume.name)})

    def test_probe_requires_entry_page_response(self):
        for body in [
            b"{}",
            b"[]",
            b"welcome",
            b'{"type":"entryPage"}',
            b'{"type":"entryPage","entryPage":false}',
            b'{"type":"statusPageMatchedDomain"}',
            b" " * 1025,
        ]:
            self.assertFalse(matches(KUMA, PROJECT_ID, body))
        for body in [
            b'{"type":"entryPage","entryPage":null}',
            b'{"type":"entryPage","entryPage":"dashboard"}',
            b'{"type":"statusPageMatchedDomain","statusPageSlug":"demo"}',
        ]:
            self.assertTrue(matches(KUMA, PROJECT_ID, body))
            self.assertFalse(matches(NGINX, PROJECT_ID, body))

    def test_only_one_writable_local_volume(self):
        mount = dict(
            Type="volume", Name=self.volume.name, Destination="/app/data", Driver="local", RW=True
        )
        for binds in [None, [], [self.volume.name + ":/app/data:rw"]]:
            self.volume.check_mount([mount], binds)
        for changes in [
            dict(Name="otro"),
            dict(Type="bind"),
            dict(Destination="/app"),
            dict(RW=False),
            dict(Driver="otro"),
        ]:
            with self.assertRaises(OwnershipError):
                self.volume.check_mount([{**mount, **changes}], None)
        for mounts, binds in [([], None), ([mount, mount], None), ([mount], ["/tmp:/app/data:rw"])]:
            with self.assertRaises(OwnershipError):
                self.volume.check_mount(mounts, binds)

    @patch("nexus.volume.docker")
    def test_existing_or_lost_volume_cannot_be_replaced(self, run):
        for key, result in [(None, self.volume.name), (KEY, "")]:
            run.reset_mock()
            run.return_value = result
            with self.assertRaises(OwnershipError):
                self.volume.prepare(key)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[:2], ("volume", "ls"))

    @patch("nexus.volume.identifiers")
    @patch("nexus.volume.docker")
    def test_volume_requires_owner_local_driver_and_exclusive_mount(self, run, users):
        labels = {PROJECT: PROJECT_ID, VOLUME_KEY: KEY}
        for change, attached in [
            ({VOLUME_KEY: "b" * 32}, []),
            ({PROJECT: "other"}, []),
            ({}, ["a" * 64]),
        ]:
            users.return_value = attached
            run.side_effect = [
                self.volume.name,
                f'"{self.volume.name}" "local" null ' + json.dumps({**labels, **change}),
            ]
            with self.assertRaises(OwnershipError):
                self.volume.prepare(KEY)
        for driver, options in [("other", "null"), ("local", '{"type":"nfs"}')]:
            run.side_effect = [
                self.volume.name,
                f'"{self.volume.name}" "{driver}" {options} ' + json.dumps(labels),
            ]
            with self.assertRaises(OwnershipError):
                self.volume.prepare(KEY)

    def test_retention_rejected_for_static_site(self):
        store = JsonStore(self.root)
        store.save(replace(store.load(), retained=KEY))
        with self.assertRaises(ValueError):
            store.load()

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_persistence_after_removal_and_panel_restart(self):
        lab = open_labs(self.root, create=True)[Site.KUMA]
        volume = DataVolume(lab.state.project, KUMA.data_path)
        lab.run(Action.INSTALL_ARMED)
        first = lab.state.resources

        def cleanup():
            if lab.state.installed:
                lab.run(Action.REMOVE)
            volume.verify(first.volume, None)
            docker("volume", "rm", volume.name)

        self.addCleanup(cleanup)
        self.assertEqual(lab.state.status, Status.HEALTHY)
        peer = docker(
            "container",
            "create",
            "--network",
            "none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--mount",
            f"type=volume,source={volume.name},target=/mnt,readonly",
            KUMA.image,
        )
        try:
            lab.monitor()
            self.assertEqual(lab.state.status, Status.UNVERIFIED)
            self.assertFalse(lab.state.auto)
            with self.assertRaises(OwnershipError):
                lab.run(Action.REMOVE)
            self.assertEqual(
                docker("container", "inspect", "--format", "{{.State.Status}}", first.container),
                "running",
            )
        finally:
            docker("container", "rm", peer)
        lab.monitor()
        self.assertFalse(lab.state.auto)
        lab.run(Action.ARM)
        marker = secrets.token_hex(16)
        docker(
            "container",
            "exec",
            first.container,
            "sh",
            "-ec",
            'test -s /app/data/kuma.db && printf %s "$1" > /app/data/nexus-lab',
            "sh",
            marker,
        )
        lab.run(Action.FAULT)
        lab.monitor()
        self.assertTrue(lab.state.attempted)
        self.assertEqual(lab.state.status, Status.HEALTHY)
        lab.run(Action.REMOVE)
        self.assertEqual(lab.state.retained, first.volume)
        lab = open_labs(self.root, create=False)[Site.KUMA]
        lab.run(Action.INSTALL)
        self.assertFalse(lab.state.auto)
        self.assertEqual(lab.state.status, Status.HEALTHY)
        extended = Compose(lab.state.project, replace(KUMA, extended=True))
        self.assertEqual(extended.probe(lab.state.resources, wait=False).status, Status.HEALTHY)
        second = lab.state.resources
        self.assertNotEqual(first.container, second.container)
        self.assertNotEqual(first.instance, second.instance)
        self.assertEqual(first.volume, second.volume)
        self.assertEqual(
            docker("container", "exec", second.container, "cat", "/app/data/nexus-lab"), marker
        )
        lab.run(Action.REMOVE)
        with restored_copy(self, self.root, Site.KUMA) as restored:
            self.assertEqual(
                docker(
                    "container",
                    "exec",
                    restored.state.resources.container,
                    "cat",
                    "/app/data/nexus-lab",
                ),
                marker,
            )

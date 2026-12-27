# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.__main__ import open_labs, security_patch
from nexus.application import Conflict, Lab, OwnershipError, Runtime, SecurityPatch, Unavailable
from nexus.catalog import GITEA, KUMA, NGINX, PREVIOUS_NGINX
from nexus.compose import Compose
from nexus.domain import Action, Observation, Resources, Site, Status
from nexus.storage import JsonStore

OLD = Resources("a" * 64, "b" * 64, "c" * 32)
NEW = Resources("d" * 64, "e" * 64, "f" * 32)


class PatchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = JsonStore(self.root)
        self.state = replace(self.store.load(), installed=True, resources=OLD)
        self.original = Mock(spec=Runtime)
        self.candidate = Mock(spec=Runtime)
        self.candidate.create.return_value = NEW
        self.original.probe.return_value = Observation(Status.HEALTHY, 31234, PREVIOUS_NGINX)
        self.candidate.probe.return_value = Observation(Status.HEALTHY, 34567, NGINX.image)
        plan = SecurityPatch(
            PREVIOUS_NGINX, NGINX.image, lambda: ("nexus-123456abcdef", self.candidate)
        )
        self.lab = Lab(self.store, self.original, self.state, plan)

    def test_patch_requires_own_permission_and_verified_target(self):
        self.lab.run(Action.ARM)
        self.lab.monitor()
        self.candidate.create.assert_not_called()
        self.lab.run(Action.PATCH_ON)
        self.lab.run(Action.PATCH_OFF)
        self.lab.monitor()
        self.candidate.create.assert_not_called()
        self.lab.run(Action.PATCH)
        self.assertEqual(self.store.load().resources, NEW)
        self.assertEqual(self.store.load().image, NGINX.image)
        self.original.remove.assert_called_once_with(OLD)
        self.assertTrue(self.lab.state.auto)
        with self.assertRaises(Conflict):
            self.lab.run(Action.PATCH)
        self.candidate.create.assert_called_once_with(None)

    def test_unhealthy_or_wrong_candidate_keeps_original_and_stops_retrying(self):
        for result in (
            Observation(Status.FAILED),
            Observation(Status.DEGRADED),
            Observation(Status.HEALTHY, 34567, "other"),
        ):
            self.candidate.reset_mock()
            self.candidate.probe.return_value = result
            self.lab.run(Action.PATCH_ON)
            self.lab.monitor()
            self.lab.monitor()
            self.assertFalse(self.store.load().patch_auto)
            self.assertEqual(self.store.load().resources, OLD)
            self.candidate.create.assert_called_once_with(None)
            self.candidate.remove.assert_called_once_with(NEW)
            self.original.remove.assert_not_called()

    def test_failed_save_does_not_remove_original(self):
        self.lab.run(Action.PATCH_ON)
        save = self.store.save

        def fail(state):
            if state.resources == NEW:
                raise OSError
            save(state)

        with patch.object(self.store, "save", side_effect=fail):
            self.lab.monitor()
        self.assertEqual(self.store.load().resources, OLD)
        self.candidate.remove.assert_called_once_with(NEW)
        self.original.remove.assert_not_called()

    def test_identity_change_or_missing_image_blocks_patch(self):
        self.lab.run(Action.PATCH_ON)
        self.original.probe.side_effect = [self.original.probe.return_value, OwnershipError]
        self.lab.monitor()
        self.assertEqual(self.lab.state.status, Status.UNVERIFIED)
        self.assertFalse(self.lab.state.patch_auto)
        self.original.remove.assert_not_called()
        self.candidate.remove.assert_called_once_with(NEW)
        self.original.probe.side_effect = None
        self.candidate.create.side_effect = Unavailable
        with self.assertRaises(Conflict):
            self.lab.run(Action.PATCH)
        self.original.remove.assert_not_called()

    def test_persistent_volumes_cannot_opt_in_and_policy_is_strict(self):
        for recipe in (KUMA, GITEA):
            self.assertIsNone(security_patch(replace(recipe, previous="old")))
        for invalid in ("yes", 1, None):
            self.store.save(replace(self.state, patch_auto=invalid))
            with self.assertRaises(ValueError):
                self.store.load()
        lab = Lab(self.store, self.original, self.state)
        for action in (Action.PATCH_ON, Action.PATCH):
            with self.assertRaises(Conflict):
                lab.run(action)
        self.original.probe.assert_not_called()

    def test_cleanup_conflict_keeps_verified_target_and_flags_manual_review(self):
        self.original.remove.side_effect = OwnershipError
        self.lab.run(Action.PATCH_ON)
        self.lab.monitor()
        self.assertEqual(self.lab.state.resources, NEW)
        self.assertFalse(self.lab.state.patch_auto)
        self.assertIn("revisar anterior", self.lab.state.events[0][1])

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_patch_preserves_old_service_until_new_probe_passes(self):
        previous = Compose(self.state.project, replace(NGINX, image=PREVIOUS_NGINX, previous=None))
        old = previous.create(None)

        def cleanup():
            state = self.store.load()
            if state.installed and state.resources != old:
                Compose(state.project).remove(state.resources)
            if previous.inventory.members("container") or previous.inventory.members("network"):
                previous.remove(old)

        self.addCleanup(cleanup)
        previous.start(old)
        self.store.save(replace(self.state, resources=old))
        lab = open_labs(self.root, create=False)[Site.FIRST]
        lab.run(Action.PATCH_ON)
        self.assertEqual(lab.state.image, PREVIOUS_NGINX)
        lab = open_labs(self.root, create=False)[Site.FIRST]
        lab.monitor()
        self.assertEqual(lab.state.status, Status.HEALTHY)
        self.assertEqual(lab.state.image, NGINX.image)
        self.assertNotEqual(lab.state.resources.container, old.container)
        self.assertNotEqual(lab.state.project, self.state.project)
        previous.inventory.check_empty()
        lab = open_labs(self.root, create=False)[Site.FIRST]
        lab.monitor()
        self.assertEqual(lab.state.status, Status.HEALTHY)
        self.assertTrue(lab.state.patch_auto)
        self.assertFalse(lab.state.auto)

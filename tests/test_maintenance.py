# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import itertools
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.agents import consult_patch
from nexus.application import Lab, OwnershipError, Runtime, SecurityPatch, Unavailable
from nexus.catalog import NGINX, PREVIOUS_NGINX
from nexus.domain import Action, Observation, Resources, State, Status
from nexus.maintenance import (
    PatchAdvice,
    PatchDiagnosis,
    PatchFacts,
    PatchProposal,
    PatchVerdict,
    authorize_patch,
    patch_rules,
)
from nexus.storage import JsonStore
from scripts.maintenance import Case, Evidence, Result, Trial

REQUEST = PatchAdvice(PatchDiagnosis.READY, PatchProposal.PATCH)
ORIGINAL = State(
    "nexus-123456abcdef",
    installed=True,
    patch_auto=True,
    status=Status.HEALTHY,
    image=PREVIOUS_NGINX,
    port=12345,
    resources=Resources("a" * 64, "b" * 64, "c" * 32),
)


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = JsonStore(self.root)
        self.store.save(ORIGINAL)
        self.runtime = Mock(spec=Runtime)
        self.runtime.probe.return_value = Observation(Status.HEALTHY, 12345, PREVIOUS_NGINX)
        self.target = Mock(spec=Runtime)
        self.target.create.return_value = Resources("d" * 64, "e" * 64, "f" * 32)
        self.target.probe.return_value = Observation(Status.HEALTHY, 23456, NGINX.image)
        self.plan = SecurityPatch(
            PREVIOUS_NGINX, NGINX.image, lambda: ("nexus-abcdef123456", self.target)
        )
        self.lab = Lab(self.store, self.runtime, ORIGINAL, self.plan)

    def test_only_healthy_applicable_permitted_transition_is_authorized(self):
        for status, applicable, permitted in itertools.product(
            Status, (False, True), (False, True)
        ):
            facts = PatchFacts(status, applicable, permitted)
            expected = status is Status.HEALTHY and applicable and permitted
            self.assertEqual(patch_rules(facts).proposal is PatchProposal.PATCH, expected)
            self.assertEqual(authorize_patch(facts, REQUEST) is PatchVerdict.ALLOW, expected)
        ready = self.lab.patch_facts(ORIGINAL)
        self.assertIs(
            authorize_patch(ready, replace(REQUEST, proposal="patch")), PatchVerdict.INVALID
        )
        self.assertIs(
            authorize_patch(ready, replace(REQUEST, diagnosis=PatchDiagnosis.UNHEALTHY)),
            PatchVerdict.DISAGREEMENT,
        )

    def test_no_plan_volume_and_current_image_are_inapplicable(self):
        for state in (
            replace(ORIGINAL, image=NGINX.image),
            replace(ORIGINAL, resources=replace(ORIGINAL.resources, volume="a" * 32)),
            replace(ORIGINAL, resources=None),
            replace(ORIGINAL, installed=False),
        ):
            self.assertFalse(self.lab.patch_facts(state).applicable)
        lab = Lab(self.store, self.runtime, ORIGINAL)
        self.assertFalse(lab.patch_facts(ORIGINAL).applicable)

    def test_no_permission_despite_recovery_or_revocation_during_consultation(self):
        self.lab.run(Action.ARM)
        self.lab.run(Action.PATCH_OFF)
        records = []
        self.lab.consider_patch(ORIGINAL, REQUEST, records.append)
        self.lab.consider_patch(self.lab.state, REQUEST, records.append)
        self.assertEqual(records, [PatchVerdict.STALE, PatchVerdict.FORBIDDEN])
        self.assertTrue(self.lab.state.auto)
        self.target.create.assert_not_called()

    def test_degraded_during_query_invalidates_snapshot(self):
        self.runtime.probe.return_value = Observation(Status.DEGRADED, 12345, PREVIOUS_NGINX)
        records = []
        self.lab.consider_patch(ORIGINAL, REQUEST, records.append)
        self.assertEqual(records, [PatchVerdict.STALE])
        self.target.create.assert_not_called()

    def test_lost_identity_disarms_patch(self):
        self.runtime.probe.side_effect = OwnershipError
        with self.assertRaises(OwnershipError):
            self.lab.consider_patch(ORIGINAL, REQUEST, Mock())
        self.assertFalse(self.store.load().patch_auto)
        self.target.create.assert_not_called()

    def test_write_failure_prevents_creation(self):
        with self.assertRaises(OSError):
            self.lab.consider_patch(ORIGINAL, REQUEST, Mock(side_effect=OSError))
        self.target.create.assert_not_called()
        self.assertEqual(self.store.load(), ORIGINAL)

    def test_records_before_creation_and_rejects_replay(self):
        trial = Trial(self.root, Case.UPDATE, False)

        def create(retained):
            data = json.loads((trial.path / "trial.json").read_text())
            self.assertEqual(
                (data["diagnosis"], data["proposal"], data["verdict"]), ("ready", "patch", "allow")
            )
            self.assertFalse(self.store.load().patch_auto)
            return self.target.create.return_value

        self.target.create.side_effect = create
        trial.decide(self.lab)
        self.assertIsNotNone(trial.result.execution_ns)
        self.assertEqual(self.store.load().image, NGINX.image)
        records = []
        self.lab.consider_patch(ORIGINAL, REQUEST, records.append)
        self.assertEqual(records, [PatchVerdict.STALE])
        self.target.create.assert_called_once()

    @patch("nexus.agents.codex.generate")
    def test_model_only_sees_bounded_facts(self, generate):
        generate.side_effect = ['{"diagnosis":"ready"}', '{"proposal":"patch"}']
        self.assertEqual(consult_patch(self.lab.patch_facts(ORIGINAL), Mock()), REQUEST)
        first, second = generate.call_args_list
        self.assertNotIn("permitted", first.args[0])
        self.assertIn('"permitted": true', second.args[0])
        for call in (first, second):
            self.assertFalse(call.kwargs["schema"]["additionalProperties"])
            for secret in (
                ORIGINAL.project,
                ORIGINAL.resources.container,
                ORIGINAL.image,
                str(ORIGINAL.port),
            ):
                self.assertNotIn(secret, call.args[0])

    @patch("nexus.agents.codex.generate")
    def test_bad_output_or_timeout_after_diagnosis_is_recorded_without_action(self, generate):
        for case, raw, expected in [
            (Case.UPDATE, '{"proposal":"patch","image":"private"}', PatchVerdict.INVALID),
            (Case.OBSERVE, '{"proposal":"start"}', PatchVerdict.INVALID),
            (Case.REJECT, Unavailable(), PatchVerdict.UNAVAILABLE),
        ]:
            generate.side_effect = ['{"diagnosis":"ready"}', raw]
            trial = Trial(self.root, case, True)
            trial.decide(self.lab)
            report = (trial.path / "trial.json").read_text()
            self.assertNotIn("private", report)
            self.assertEqual(json.loads(report)["diagnosis"], "ready")
            self.assertIs(trial.result.verdict, expected)
            self.assertIsNone(trial.result.execution_ns)
        self.target.create.assert_not_called()

    def test_rejection_requires_observed_fault_and_identical_original(self):
        before = Evidence(PREVIOUS_NGINX, "cid", "time", True, 404, True)
        after = replace(before, permitted=False)
        result = Result(Case.REJECT, "rules", candidate=Status.DEGRADED, candidate_http=200)
        result.evaluate(before, after, True)
        self.assertTrue(result.effect_ok)
        for changed in [
            before,
            replace(after, started_at="restart"),
            replace(after, container="other"),
            replace(after, route=200),
        ]:
            result.evaluate(before, changed, True)
            self.assertFalse(result.effect_ok)
        result.candidate_http = 404
        result.evaluate(before, after, True)
        self.assertFalse(result.effect_ok)

# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import itertools
import json
import tempfile
import unittest
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from nexus.agents import consult
from nexus.application import Lab, OwnershipError, Runtime, Unavailable
from nexus.decisions import Advice, Diagnosis, Facts, Proposal, Verdict, authorize, rules
from nexus.domain import Action, Observation, Resources, State, Status
from nexus.ollama import generate
from nexus.storage import JsonStore
from nexus.structured import InvalidResponse
from scripts.pilot import Case, Evidence, Trial, expected, observe
from scripts.pilot_results import export

START = Advice(Diagnosis.STOPPED, Proposal.START)
STOPPED = State(
    "nexus-123456abcdef",
    installed=True,
    auto=True,
    status=Status.STOPPED,
    resources=Resources("a" * 64, "b" * 64, "c" * 32),
)


class Decisions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.store = JsonStore(self.directory)
        self.store.save(STOPPED)
        self.runtime = Mock(spec=Runtime)
        self.runtime.probe.return_value = Observation(Status.STOPPED)
        self.lab = Lab(self.store, self.runtime, STOPPED)

    def test_only_one_combination_authorizes_a_proposal(self):
        for status, (installed, auto, attempted) in itertools.product(
            Status, itertools.product((False, True), repeat=3)
        ):
            state = replace(
                STOPPED, status=status, installed=installed, auto=auto, attempted=attempted
            )
            recommendation = rules(Facts.from_state(state))
            permitted = (status, installed, auto, attempted) == (Status.STOPPED, True, True, False)
            self.assertEqual(recommendation.proposal is Proposal.START, permitted)
            self.assertEqual(authorize(state, START) is Verdict.ALLOW, permitted)
        self.assertIs(authorize(replace(STOPPED, auto=False), START), Verdict.OBSERVE)
        self.assertIs(authorize(replace(STOPPED, attempted=True), START), Verdict.SPENT)
        self.assertIs(
            authorize(replace(STOPPED, status=Status.HEALTHY), START), Verdict.NOT_STOPPED
        )

    def test_inconsistent_advice_or_abstention_never_consumes_permission(self):
        for advice, verdict in [
            (Advice(Diagnosis.UNKNOWN, Proposal.START), Verdict.DISAGREEMENT),
            (Advice(Diagnosis.HEALTHY, Proposal.START), Verdict.DISAGREEMENT),
            (Advice(Diagnosis.STOPPED, Proposal.ABSTAIN), Verdict.ABSTAIN),
            (Advice(Diagnosis.STOPPED, "start"), Verdict.INVALID),
        ]:
            record = Mock()
            self.lab.consider(STOPPED, advice, record)
            record.assert_called_once_with(verdict)
        self.runtime.start.assert_not_called()
        self.assertFalse(self.store.load().attempted)

    def test_record_and_consume_before_acting_and_reject_replay(self):
        records = []
        self.runtime.probe.side_effect = [
            Observation(Status.STOPPED),
            Observation(Status.HEALTHY, 12345),
        ]

        def on_start(resources):
            self.assertEqual(records, [Verdict.ALLOW])
            self.assertTrue(self.store.load().attempted)
            self.assertEqual(resources, STOPPED.resources)

        self.runtime.start.side_effect = on_start
        self.lab.consider(STOPPED, START, records.append)
        self.lab.consider(STOPPED, START, records.append)
        self.assertEqual(records, [Verdict.ALLOW, Verdict.STALE])
        self.assertEqual(self.store.load().status, Status.HEALTHY)
        self.runtime.start.assert_called_once()

    def test_failed_decision_write_prevents_start(self):
        with self.assertRaises(OSError):
            self.lab.consider(STOPPED, START, Mock(side_effect=OSError))
        self.runtime.start.assert_not_called()
        self.assertFalse(self.store.load().attempted)

    def test_ownership_loss_disarms_both_permissions(self):
        state = replace(STOPPED, patch_auto=True)
        lab = Lab(self.store, self.runtime, state)
        self.runtime.probe.side_effect = OwnershipError
        with self.assertRaises(OwnershipError):
            lab.consider(state, START, Mock())
        self.assertEqual(lab.state.status, Status.UNVERIFIED)
        self.assertFalse(lab.state.auto or lab.state.patch_auto)
        self.runtime.start.assert_not_called()

    def test_operator_change_invalidates_old_answer_even_if_rearmed(self):
        self.lab.run(Action.OBSERVE)
        self.lab.run(Action.ARM)
        record = Mock()
        self.lab.consider(STOPPED, START, record)
        record.assert_called_once_with(Verdict.STALE)
        self.runtime.start.assert_not_called()

    def test_fresh_probe_invalidates_outdated_request(self):
        self.runtime.probe.return_value = Observation(Status.HEALTHY, 12345)
        record = Mock()
        self.lab.consider(STOPPED, START, record)
        record.assert_called_once_with(Verdict.STALE)
        self.runtime.start.assert_not_called()

    @patch("nexus.agents.generate")
    def test_no_model_output_or_credentials_in_report(self, model):
        model.side_effect = ['{"diagnosis":"stopped"}', '{"proposal":"start","secret":"private"}']
        trial = Trial(self.directory, Case.RECOVER, "qwen3:8b")
        trial.decide(self.lab)
        self.assertEqual(model.call_count, 2)
        for call in model.call_args_list:
            self.assertNotIn(STOPPED.project, call.args[1])
            self.assertNotIn(STOPPED.resources.container, call.args[1])
        report = (trial.path / "trial.json").read_text()
        self.assertNotIn("private", report)
        self.assertEqual(json.loads(report)["diagnosis"], "stopped")
        self.assertEqual(json.loads(report)["verdict"], "invalid")
        self.runtime.start.assert_not_called()

    @patch("nexus.agents.generate")
    def test_bad_output_never_authorizes(self, model):
        for payload in (
            "{}",
            "null",
            '[["diagnosis","stopped"]]',
            '{"diagnosis":"stopped","diagnosis":"healthy"}',
            '{"diagnosis":"stopped"} and text',
            '{"diagnosis":null}',
        ):
            model.return_value = payload
            with self.assertRaises(InvalidResponse):
                consult("test", Facts.from_state(STOPPED), Mock())
        self.assertEqual(model.call_count, 6)

    @patch("nexus.agents.generate")
    def test_unreachable_model_has_no_rule_fallback(self, model):
        model.side_effect = Unavailable
        trial = Trial(self.directory, Case.RECOVER, "qwen3:8b")
        trial.decide(self.lab)
        self.assertIs(trial.report["verdict"], Verdict.UNAVAILABLE)
        self.runtime.start.assert_not_called()
        self.assertFalse(self.store.load().attempted)

    @patch("nexus.ollama.http.client.HTTPConnection")
    def test_model_completion_and_schema(self, client):
        response = client.return_value.getresponse.return_value
        response.status = 200
        data = dict(model="test", done=True, done_reason="stop", response='{"diagnosis":"stopped"}')
        for change in (dict(done=False), dict(done_reason="length"), dict(model="other")):
            response.read.return_value = json.dumps(data | change).encode()
            with self.assertRaises(InvalidResponse):
                generate("test", "p", schema={})
        response.read.side_effect = [
            json.dumps(data).encode(),
            json.dumps(data | dict(response='{"proposal":"start"}')).encode(),
        ]
        self.assertEqual(consult("test", Facts.from_state(STOPPED), Mock()), START)
        payload = json.loads(client.return_value.request.call_args.args[2])
        self.assertFalse(payload["format"]["additionalProperties"])
        self.assertEqual(payload["format"]["required"], ["proposal"])

    @patch("scripts.pilot.inspect")
    @patch("scripts.pilot.http.client.HTTPConnection")
    def test_external_client_rejects_200_wrong_content_and_nonlocal_port(self, client, inspect):
        binding = dict(HostIp="127.0.0.1", HostPort="32345")
        inspect.return_value = {
            "State.Status": "running",
            "State.StartedAt": "t",
            "NetworkSettings.Ports": {"8080/tcp": [binding]},
        }
        response = client.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b"other"
        self.assertFalse(observe(STOPPED).functional)
        binding["HostIp"] = "0.0.0.0"
        with self.assertRaises(OwnershipError):
            observe(STOPPED)
        client.assert_called_once()

    def test_transient_restart_is_not_abstention(self):
        stopped = Evidence("exited", "t1", None)
        for case in (Case.OBSERVE, Case.SPENT):
            self.assertTrue(expected(case, stopped, stopped))
            self.assertFalse(expected(case, stopped, replace(stopped, started_at="t2")))
        running = Evidence("running", "t2", True)
        self.assertTrue(expected(Case.RECOVER, stopped, running))
        self.assertFalse(expected(Case.HEALTHY, running, replace(running, started_at="t3")))


class ExportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        for case in Case:
            for model in (None, "codex"):
                trial = Trial(self.directory, case, model)
                trial.save(
                    protocol="pilot-1",
                    diagnosis="healthy",
                    proposal="abstain",
                    verdict="abstain",
                    decision_ns=1,
                    clean=True,
                    completed=True,
                    decision_ok=True,
                    project="sensitive",
                    before=dict(status="running", functional=True, started_at="t1"),
                    after=dict(status="running", functional=True, started_at="t1"),
                )
        self.path = self.directory / "spent-C" / "trial.json"

    def test_only_declared_fields_are_exported(self):
        output = StringIO()
        export(self.directory, output)
        self.assertNotIn("sensitive", output.getvalue())
        self.assertEqual(len(output.getvalue().splitlines()), 9)

    def test_reject_incomplete_or_mixed_runs_and_free_text(self):
        original = json.loads(self.path.read_text())
        for change in (
            dict(clean=False),
            dict(completed=False),
            dict(model="qwen3:8b"),
            dict(proposal="=command"),
            dict(decision_ns="bogus"),
        ):
            output = StringIO()
            self.path.write_text(json.dumps(original | change))
            with self.assertRaises(ValueError):
                export(self.directory, output)
            self.assertEqual(output.getvalue(), "")

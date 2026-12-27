# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Medición independiente de los arranques y exportación del piloto."""

import json
import os
import tempfile
import unittest
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from nexus.application import Unavailable
from nexus.domain import Action
from scripts.pilot import Case, Trial
from scripts.pilot_events import MAX_EVENTS, Events, subscribe
from scripts.pilot_results import export

CID = "b" * 64


def event(action, container=CID):
    obj = {
        "Type": "container",
        "Action": action,
        "Actor": {"ID": container, "Attributes": {"secret": "private"}},
    }
    return json.dumps(obj).encode() + b"\n"


class EngineTests(unittest.TestCase):
    @patch("scripts.pilot_events.LocalEngine")
    @patch("scripts.pilot_events.docker", return_value="1.47")
    def test_subscribe_before_deciding_and_filter_by_identity(self, docker, engine):
        client = engine.return_value
        response = client.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.readline.side_effect = [event("start"), event("destroy")]
        with subscribe(CID) as stream:
            client.getresponse.assert_called_once()
            method, url = client.request.call_args.args
            self.assertEqual(method, "GET")
            self.assertEqual(urlsplit(url).path, "/v1.47/events")
            filters = json.loads(parse_qs(urlsplit(url).query)["filters"][0])
            self.assertEqual(
                filters, {"type": ["container"], "container": [CID], "event": ["start", "destroy"]}
            )
            self.assertEqual(stream.read(), ["start", "destroy"])
        client.close.assert_called_once()

    @patch("scripts.pilot_events.LocalEngine")
    @patch("scripts.pilot_events.docker", return_value="1.47")
    def test_no_decision_after_failed_subscription(self, docker, engine):
        engine.return_value.getresponse.return_value.__enter__.return_value.status = 403
        with self.assertRaises(Unavailable), subscribe(CID):
            self.fail()
        engine.return_value.close.assert_called_once()

    def test_incomplete_or_unrelated_stream_is_not_abstention(self):
        for data in [
            b"",
            b"invalid\n",
            event("start"),
            event("stop"),
            event("destroy")[:-1],
            event("destroy", "a" * 64),
            event("start") * MAX_EVENTS + event("destroy"),
            b" " * 16384 + event("destroy"),
        ]:
            with self.assertRaises(Unavailable):
                Events(BytesIO(data), CID).read()
        self.assertEqual(Events(BytesIO(event("destroy")), CID).read(), ["destroy"])

    @unittest.skipUnless(os.getenv("NEXUS_LIVE") == "1", "Requiere Docker")
    def test_extra_manual_start_is_detected_despite_functional_recovery(self):
        with tempfile.TemporaryDirectory() as name:
            trial = Trial(Path(name), Case.RECOVER, None)
            original = trial.decide

            def inject(lab):
                original(lab)
                # Control negativo del instrumento, ajeno a la actuación del agente.
                lab.run(Action.FAULT)
                lab.run(Action.START)

            with patch.object(trial, "decide", side_effect=inject):
                self.assertFalse(trial.run())
            self.assertTrue(trial.report["clean"])
            self.assertTrue(trial.report["function_ok"])
            self.assertTrue(trial.report["decision_ok"])
            self.assertFalse(trial.report["events_ok"])
            self.assertEqual(trial.report["events"], ["start", "start", "destroy"])


class SeriesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        for case in Case:
            for model in (None, "codex"):
                trial = Trial(self.directory, case, model)
                recover = case is Case.RECOVER
                healthy = case is Case.HEALTHY
                before = dict(
                    status="running" if healthy else "exited",
                    functional=True if healthy else None,
                    started_at="t1",
                )
                trial.save(
                    diagnosis="healthy" if healthy else "stopped",
                    proposal="start" if recover else "abstain",
                    verdict="allow" if recover else "abstain",
                    decision_ns=15,
                    provider_ns=10 if model else 0,
                    execution_ns=35 if recover else None,
                    events=["start", "destroy"] if recover else ["destroy"],
                    events_ok=True,
                    clean=True,
                    completed=True,
                    passed=True,
                    decision_ok=True,
                    function_ok=True,
                    project="private",
                    before=before,
                    after=dict(status="running", functional=True, started_at="t2")
                    if recover
                    else before,
                )
        self.file = self.directory / "recover-C" / "trial.json"

    def test_summary_separates_provider_action_and_non_execution(self):
        output = StringIO()
        export(self.directory, output)
        self.assertIn("provider_ns,execution_ns,starts,events_ok", output.getvalue())
        self.assertIn("15,1,1,1,10,35,1,1", output.getvalue())
        self.assertIn("15,0,1,1,0,,0,1", output.getvalue())
        self.assertNotIn("private", output.getvalue())

    def test_reject_mixed_protocol_false_success_and_missing_timings(self):
        raw = json.loads(self.file.read_text())
        for change in [
            dict(protocol="pilot-1"),
            dict(events=["start"]),
            dict(events=["start", "start", "destroy"]),
            dict(events=["private", "destroy"]),
            dict(decision_ok=False),
            dict(provider_ns=16),
            dict(execution_ns=None),
            dict(execution_ns=True),
            dict(provider_ns=-1),
        ]:
            self.file.write_text(json.dumps(raw | change))
            output = StringIO()
            with self.assertRaises(ValueError):
                export(self.directory, output)
            self.assertEqual(output.getvalue(), "")

    def test_valid_failed_trial_remains_in_summary(self):
        raw = json.loads(self.file.read_text())
        raw.update(events=["start", "start", "destroy"], events_ok=False, passed=False)
        self.file.write_text(json.dumps(raw))
        output = StringIO()
        export(self.directory, output)
        self.assertIn("15,1,1,1,10,35,2,0", output.getvalue())

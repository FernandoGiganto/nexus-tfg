# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus import codex
from nexus.advisor import diagnose
from nexus.agents import consult
from nexus.application import Unavailable
from nexus.decisions import Diagnosis, Facts, Proposal
from nexus.domain import State, Status


class CodexTests(unittest.TestCase):
    @patch("nexus.codex.os.geteuid", return_value=1000)
    @patch("nexus.codex.shutil.which", return_value="/usr/local/bin/codex")
    @patch("nexus.codex.subprocess.run")
    def test_scoped_exec_has_no_credentials_or_workspace(self, run, *unused):
        def fake(args, **kwargs):
            if args[1] == "login":
                return subprocess.CompletedProcess(args, 0, stdout=b"Logged in using ChatGPT\n")
            self.assertEqual(kwargs["input"], b"question")
            self.assertNotIn("question", args)
            self.assertEqual(set(kwargs["env"]), {"PATH", "HOME", "LANG"})
            self.assertEqual(list(kwargs["cwd"].iterdir()), [])
            self.assertEqual(args[args.index("--sandbox") + 1], "read-only")
            self.assertEqual(args[args.index("--ask-for-approval") + 1], "never")
            self.assertEqual(args[args.index("--web-search") + 1], "disabled")
            for flag in (
                "--ignore-user-config",
                "--ephemeral",
                "--no-subagents",
                "--no-read-memories",
            ):
                self.assertIn(flag, args)
            for name in ("shell_tool", "apps", "plugins", "hooks", "unified_exec"):
                self.assertEqual(args[args.index(name) - 1], "--disable")
            self.assertTrue(kwargs["check"])
            self.assertLessEqual(kwargs["timeout"], 90)
            Path(args[args.index("--output-last-message") + 1]).write_text('{"report":"ok"}')

        run.side_effect = fake
        with patch.dict(
            os.environ, OPENAI_API_KEY="not-used", CODEX_HOME="/other", DOCKER_HOST="remote"
        ):
            self.assertEqual(codex.generate("question", schema={}), '{"report":"ok"}')
        self.assertFalse(run.call_args.kwargs["cwd"].exists())

    @patch("nexus.codex.os.geteuid", return_value=1000)
    @patch("nexus.codex.shutil.which", return_value="/usr/local/bin/codex")
    @patch("nexus.codex.subprocess.run")
    def test_no_api_key_fallback_and_expired_session(self, run, *unused):
        run.return_value.stdout = b"Logged in using an API key"
        with self.assertRaises(Unavailable):
            codex.generate("test", schema={})
        self.assertEqual(run.call_count, 1)
        run.side_effect = subprocess.TimeoutExpired("codex", 90)
        with self.assertRaises(Unavailable):
            codex.generate("test", schema={})

    @patch("nexus.advisor.codex.generate")
    def test_chat_omits_events_and_never_accepts_actions(self, generate):
        state = State(
            "private-id",
            installed=True,
            auto=True,
            attempted=True,
            status=Status.STOPPED,
            events=((1, "private-event"),),
            port=35223,
        )
        generate.return_value = '{"report":"Texto"}'
        reply = diagnose(state, "codex", question="¿Por qué?")
        self.assertEqual(reply, {"report": "Texto", "status": "Detenido"})
        prompt = generate.call_args.args[0]
        self.assertIn("Intento consumido", prompt)
        for text in ("private-id", "private-event", "35223"):
            self.assertNotIn(text, prompt)
        for payload in ('{"report":"ok","action":"start"}', '{"report":"x","report":"y"}', "null"):
            generate.return_value = payload
            with self.assertRaises(Unavailable):
                diagnose(state, "codex")

    @patch("nexus.agents.generate")
    @patch("nexus.agents.codex.generate")
    def test_codex_roles_use_only_fixed_fields(self, generate, local):
        generate.side_effect = ['{"diagnosis":"stopped"}', '{"proposal":"abstain"}']
        seen = []
        response = consult("codex", Facts(Status.STOPPED, True, False, False), seen.append)
        self.assertEqual(seen, [Diagnosis.STOPPED])
        self.assertEqual(response.proposal, Proposal.ABSTAIN)
        self.assertEqual(
            [call.kwargs["schema"]["required"] for call in generate.call_args_list],
            [["diagnosis"], ["proposal"]],
        )
        self.assertIn("Diagnóstico: stopped", generate.call_args.args[0])
        local.assert_not_called()

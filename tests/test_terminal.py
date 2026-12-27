# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Salida del instalador con APT simulado, sin privilegios ni red."""

import os
import pty
import select
import subprocess
import tempfile
import unittest
from pathlib import Path

SHELL = ["/bin/sh", "-eu", "-c", ". ./scripts/bootstrap.sh; run_apt --no-remove upgrade"]
APT = r"""#!/bin/sh
echo "Get:1 http://example.invalid package"
echo "212 upgraded, 2 newly installed, 0 to remove and 0 not upgraded."
printf "Continue? [Y/n] "
read -r answer || exit 1
[ "$answer" = y ] || exit 100
echo "Unpacking package (1.0) ..."
echo "Setting up package (1.0) ..."
echo "Configurando otro (2.0) ..."
echo "Unexpected message"
echo "W: warning" >&2
"""


class TerminalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sudo = Path(directory.name) / "sudo"
        sudo.write_text(APT)
        sudo.chmod(0o700)
        self.env = {"PATH": directory.name, "TERM": "xterm-256color"}

    def test_summary_retains_review_and_warnings_without_ansi_in_pipe(self):
        result = subprocess.run(SHELL, input="y\n", env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("212 upgraded", result.stdout)
        self.assertIn("Unexpected message", result.stdout)
        self.assertIn("W: warning", result.stderr)
        for hidden in ("Get:1", "Setting up", "Configurando", "\x1b"):
            self.assertNotIn(hidden, result.stdout)

    def test_verbose_bypasses_filter(self):
        result = subprocess.run(
            SHELL,
            input="y\n",
            env=dict(self.env, NEXUS_VERBOSE="1"),
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Setting up package", result.stdout)
        self.assertIn("Get:1", result.stdout)

    def test_prompt_without_newline_is_shown_before_answer_and_cancel_is_preserved(self):
        with subprocess.Popen(
            SHELL, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=self.env
        ) as process:
            try:
                output = b""
                while b"Continue? [Y/n]" not in output:
                    self.assertTrue(select.select([process.stdout], [], [], 3)[0])
                    chunk = os.read(process.stdout.fileno(), 4096)
                    self.assertTrue(chunk)
                    output += chunk
                process.communicate(b"n\n", timeout=3)
                self.assertEqual(process.returncode, 100)
            finally:
                if process.poll() is None:
                    process.communicate(timeout=3)

    def test_real_terminal_updates_counters_in_place(self):
        master, slave = pty.openpty()
        try:
            result = subprocess.run(
                SHELL, input=b"y\n", env=self.env, stdout=slave, stderr=subprocess.PIPE, timeout=5
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(select.select([master], [], [], 2)[0])
            output = os.read(master, 4096)
            self.assertIn(b"\r\x1b[K", output)
            self.assertIn(b"Descargas 1", output)
            self.assertIn(b"Configurados 2", output)
            self.assertNotIn(b"Setting up", output)
        finally:
            os.close(slave)
            os.close(master)

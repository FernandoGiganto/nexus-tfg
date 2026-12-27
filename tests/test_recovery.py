# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import getpass
import os
import pty
import select
import subprocess
import tempfile
import termios
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from nexus.access import Access
from nexus.accounts import Accounts, Role
from nexus.recovery import recover
from nexus.storage import JsonStore, locked_directory

OLD = "credencial temporal de prueba"
NEW = "otra credencial para pruebas"


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.file = self.directory / "accounts.json"
        with locked_directory(self.directory, create=True):
            store = JsonStore(self.directory)
            store.save(replace(store.load(), installed=True, auto=True, attempted=True))
            accounts = Accounts(self.directory)
            accounts.add("operador", OLD)

    def test_running_panel_blocks_recovery_before_prompt(self):
        original = self.file.read_bytes()
        with locked_directory(self.directory, create=True), patch("builtins.input") as prompt:
            with self.assertRaises(BlockingIOError):
                recover(self.directory)
            prompt.assert_not_called()
        self.assertEqual(self.file.read_bytes(), original)

    def test_missing_installation_is_not_created(self):
        missing = self.directory / "missing"
        with self.assertRaises(FileNotFoundError):
            recover(missing)
        self.assertFalse(missing.exists())

    def test_invalid_or_exposed_accounts_are_not_overwritten(self):
        valid = self.file.read_bytes()
        for data, mode in [
            (valid, 0o644),
            (b'{"version":1,"users":[]}', 0o600),
            (valid.replace(b"operador", b"bad name"), 0o600),
            (valid.replace(b'"salt": "', b'"salt": "X'), 0o600),
            (valid.replace(b'"verifier": "', b'"verifier": "X'), 0o600),
            (valid.replace(b"admin", b"viewer"), 0o600),
        ]:
            with self.subTest(mode=mode), patch("builtins.input") as prompt:
                self.file.write_bytes(data)
                self.file.chmod(mode)
                with self.assertRaises((PermissionError, ValueError)):
                    recover(self.directory)
                prompt.assert_not_called()
                self.assertEqual(self.file.read_bytes(), data)

    def test_cancellation_and_validation_preserve_accounts(self):
        original = self.file.read_bytes()
        for name, answers, error in [
            ("otro", [], SystemExit),
            ("operador", [NEW, OLD], SystemExit),
            ("operador", [OLD, OLD], SystemExit),
            ("operador", ["breve", "breve"], SystemExit),
            ("operador", ["🙂" * 65] * 2, SystemExit),
            ("operador", [NEW + "\r"] * 2, SystemExit),
            ("operador", [NEW, EOFError], EOFError),
            ("operador", [getpass.GetPassWarning], getpass.GetPassWarning),
        ]:
            with (
                self.subTest(name=name, error=error),
                patch("builtins.print"),
                patch("builtins.input", return_value=name),
                patch("getpass.getpass", side_effect=answers),
                self.assertRaises(error),
            ):
                recover(self.directory)
            self.assertEqual(self.file.read_bytes(), original)

    def test_cannot_promote_reader_or_create_account(self):
        accounts = Accounts(self.directory)
        accounts.add("lector", OLD)
        original = self.file.read_bytes()
        for name in ("lector", "missing"):
            with self.assertRaises(ValueError):
                accounts.reset_admin(name, NEW)
        self.assertEqual(self.file.read_bytes(), original)

    def test_save_failure_preserves_previous_verifier(self):
        accounts = Accounts(self.directory)
        original = accounts.users.copy()
        with patch("nexus.accounts.write_private", side_effect=OSError), self.assertRaises(OSError):
            accounts.reset_admin("operador", NEW)
        self.assertEqual(accounts.users, original)
        self.assertEqual(Accounts(self.directory).users, original)

    def test_rejects_noninteractive_input_and_extra_arguments(self):
        original = self.file.read_bytes()
        for args in [[], ["extra"]]:
            result = subprocess.run(
                ["./install.sh", "--reset-admin", *args],
                env=dict(os.environ, NEXUS_STATE=str(self.directory)),
                input=f"operador\n{NEW}\n{NEW}\n",
                text=True,
                capture_output=True,
                timeout=10,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(NEW, result.stdout + result.stderr)
            self.assertEqual(self.file.read_bytes(), original)

    @unittest.skipIf(os.geteuid() == 0, "El instalador rechaza root")
    def test_terminal_reset_preserves_project_and_reader(self):
        accounts = Accounts(self.directory)
        accounts.add("lector", OLD)
        state = self.directory / "state.json"
        original = state.read_bytes()
        previous = Access(accounts, None)
        token = previous.login("operador", OLD)
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        proc = subprocess.Popen(
            ["./install.sh", "--reset-admin"],
            env=dict(os.environ, NEXUS_STATE=str(self.directory), DOCKER_HOST="invalid"),
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
        )
        output = bytearray()

        def wait_for(prompt):
            while prompt.encode() not in output:
                self.assertTrue(
                    select.select([master], [], [], 10)[0], "Falta la pregunta de la terminal"
                )
                output.extend(os.read(master, 4096))

        try:
            wait_for("Escribe operador")
            os.write(master, b"operador\n")
            for prompt in ("Nueva contraseña", "Repite la contraseña"):
                wait_for(prompt)
                self.assertFalse(termios.tcgetattr(slave)[3] & termios.ECHO)
                os.write(master, (NEW + "\n").encode())
            wait_for("Contraseña actualizada")
            self.assertEqual(proc.wait(timeout=10), 0)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
        self.assertNotIn(NEW.encode(), output)
        self.assertEqual(state.read_bytes(), original)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(NEW, self.file.read_text())
        updated = Accounts(self.directory)
        self.assertEqual(updated.users["lector"], accounts.users["lector"])
        self.assertEqual(updated.users["operador"].role, Role.ADMIN)
        self.assertNotEqual(updated.users["operador"].salt, accounts.users["operador"].salt)
        current = Access(updated, None)
        self.assertIsNone(current.identify("Bearer " + token))
        self.assertIsNone(current.login("operador", OLD))
        self.assertIsNotNone(current.login("operador", NEW))

# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from nexus.access import LINK_SECONDS, SESSION_SECONDS, Access, Throttled
from nexus.accounts import Accounts, Role

PASSWORD = "ejemplo de prueba local"


class AccessTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.now = 0
        self.access = Access(Accounts(self.directory), "link", lambda: self.now)

    def register(self):
        return self.access.register("Bearer link", "admin", PASSWORD)

    def test_one_session_even_with_concurrent_requests(self):
        with ThreadPoolExecutor(4) as pool:
            issued = list(pool.map(lambda _: self.register(), range(8)))
        self.assertEqual(issued.count(None), 7)
        self.assertIsNone(self.access.identify("Bearer link"))

    def test_expired_link(self):
        self.now = LINK_SECONDS
        self.assertIsNone(self.register())
        self.assertFalse(self.access.accounts.users)

    def test_absolute_expiry(self):
        auth = "Bearer " + self.register()
        self.now = SESSION_SECONDS - 1
        self.assertEqual(self.access.identify(auth), ("admin", Role.ADMIN))
        self.now += 1
        self.assertIsNone(self.access.identify(auth))

    def test_persistent_accounts_and_volatile_sessions(self):
        auth = "Bearer " + self.register()
        file = self.directory / "accounts.json"
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(PASSWORD, file.read_text())
        self.assertNotIn(auth[7:], file.read_text())
        access = Access(Accounts(self.directory), "second")
        self.assertIsNone(access.register("Bearer second", "other", PASSWORD))
        self.assertIsNone(access.identify(auth))
        self.assertIsNone(access.login("admin", "wrong"))
        self.assertIsNotNone(access.login("admin", PASSWORD))

    @patch("nexus.accounts.derive", return_value="test")
    def test_limit_failures(self, derive):
        for _ in range(5):
            self.assertIsNone(self.access.login("unknown", PASSWORD))
        with self.assertRaises(Throttled):
            self.access.login("unknown", PASSWORD)
        self.assertEqual(derive.call_count, 5)
        self.now += 61
        self.assertIsNone(self.access.login("unknown", PASSWORD))

    def test_invalid_registration_preserves_link(self):
        with self.assertRaises(ValueError):
            self.access.register("Bearer link", "admin", "short")
        self.assertIsNotNone(self.register())

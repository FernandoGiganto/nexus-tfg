import unittest
from concurrent.futures import ThreadPoolExecutor

from nexus.access import LINK_SECONDS, SESSION_SECONDS, Access


class AccessTest(unittest.TestCase):
    def test_one_session_even_with_concurrent_requests(self):
        access = Access("link")
        with ThreadPoolExecutor(4) as pool:
            issued = list(pool.map(access.redeem, ["Bearer link"] * 8))
        self.assertEqual(issued.count(None), 7)
        self.assertFalse(access.accepts("Bearer link"))

    def test_expired_link(self):
        now = 0
        access = Access("link", lambda: now)
        now = LINK_SECONDS
        self.assertIsNone(access.redeem("Bearer link"))

    def test_absolute_expiry(self):
        now = 0
        access = Access("link", lambda: now)
        self.assertIsNone(access.redeem("Bearer wrong"))
        auth = "Bearer " + access.redeem("Bearer link")
        now = SESSION_SECONDS - 1
        self.assertTrue(access.accepts(auth))
        now += 1
        self.assertFalse(access.accepts(auth))

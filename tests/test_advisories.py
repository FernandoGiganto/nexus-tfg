# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import unittest
from unittest.mock import Mock, patch

from nexus.advisories import MAX_BYTES, Notice, affected, fetch, github_notices, nginx_notices
from nexus.catalog import NGINX, PREVIOUS_NGINX
from nexus.security import INTERVAL, RETRY, SecurityAgent, component, platform

REPO = "go-gitea/gitea"
KEY = "GHSA-abcd-efgh-1234"


def row(interval, fixed="2.4.0", **changes):
    return json.dumps(
        [
            {
                "ghsa_id": KEY,
                "state": "published",
                "severity": "high",
                "html_url": "http://other.invalid",
                "summary": "<img src=x>",
                "vulnerabilities": [
                    dict(vulnerable_version_range=interval, patched_versions=fixed)
                ],
                **changes,
            }
        ]
    ).encode()


class BulletinTests(unittest.TestCase):
    def test_strict_release_intervals(self):
        for interval in ("1.2.3", "1.2.3 - 1.2.4", ">= 1.2 && < 1.2.10", ">v1.2.2, <=1.2.3"):
            self.assertTrue(affected("1.2.3", interval))
        for interval in ("<1.2.3", ">1.2.3", "1.2.0-1.2.2", ">=1.2.10"):
            self.assertIs(affected("1.2.3", interval), False)
        for interval in ("1.2.x", "1.2.3,1.3.4", ">1.0.0 || <2.0.0", "1.2.3-beta", None, "x" * 181):
            self.assertIsNone(affected("1.2.3", interval))

    def test_ignores_external_links_and_withdrawn_advisories(self):
        self.assertEqual(
            github_notices(REPO, "2.3.9", row("< 2.4.0")),
            [
                Notice(
                    KEY,
                    f"https://github.com/{REPO}/security/advisories/{KEY}",
                    "high",
                    "2.4.0",
                    False,
                )
            ],
        )
        self.assertEqual(github_notices(REPO, "2.4.0", row("< 2.4.0")), [])
        self.assertEqual(github_notices(REPO, "2.3.9", row("< 2.4.0", withdrawn_at="2025")), [])
        for data in [b"{}", b"[1]", row("*", ghsa_id="../remove"), row("*", state="draft")]:
            with self.assertRaises(ValueError):
                github_notices(REPO, "2.3.9", data)

    def test_unknown_or_contradictory_ranges_are_flagged(self):
        for data in [row("*"), row(">=1.0.0", "1.1.1"), row([], fixed="; sh")]:
            result = github_notices(REPO, "2.3.9", data)
            self.assertTrue(result[0].uncertain)
            self.assertIsNone(result[0].fixed)

    def test_nginx_stable_branch_and_separate_intervals(self):
        raw = b"<li><p>CVE-2026-1234<br>Not vulnerable: 1.31.9+, 1.30.5+<br>Vulnerable: 1.0.1-1.31.8</p></li>"
        self.assertEqual(nginx_notices("1.30.5", raw), [])
        self.assertEqual(nginx_notices("1.30.4", raw)[0].fixed, "1.30.5")
        self.assertEqual(nginx_notices("1.31.2", raw)[0].fixed, "1.31.9")
        split = raw.replace(b"1.0.1-1.31.8", b"1.30.1-1.30.4, 1.31.0-1.31.8")
        self.assertEqual(nginx_notices("1.29.2", split), [])
        self.assertTrue(
            nginx_notices("1.30.2", raw.replace(b"1.0.1-1.31.8", b"unknown"))[0].uncertain
        )
        with self.assertRaises(ValueError):
            nginx_notices("1.30.2", b"<html>Error</html>")

    @patch("nexus.advisories.http.client.HTTPSConnection")
    def test_fixed_endpoints_no_redirect_or_version_disclosure(self, client):
        for path in ["https://other.invalid", "../remove", "127.0.0.1", "go-gitea/gitea?x"]:
            with self.assertRaises(ValueError):
                fetch(path, "1.2.3")
        client.assert_not_called()
        response = client.return_value.getresponse.return_value
        for code, data in [(302, b"[]"), (429, b"[]"), (200, b" " * (MAX_BYTES + 1))]:
            response.status = code
            response.read.return_value = data
            with self.assertRaises(ValueError):
                fetch(REPO, "1.2.3")
        client.assert_called_with("api.github.com", timeout=8)
        self.assertNotIn("1.2.3", str(client.return_value.request.call_args))
        self.assertEqual(client.return_value.close.call_count, 3)

    @patch("nexus.security.docker", side_effect=["27.1.2-0ubuntu1~24.04.1", "v2.39.0"])
    def test_inventory_uses_only_registered_images_and_platform_versions(self, docker):
        self.assertEqual([item.version for item in platform()], ["27.1.2", "2.39.0"])
        self.assertEqual(component(NGINX, PREVIOUS_NGINX).version, "1.27.5")
        self.assertEqual(component(NGINX, NGINX.image).version, "1.30.9")
        self.assertIsNone(component(NGINX, "other"))

    @patch("nexus.security.time.monotonic")
    @patch("nexus.security.fetch")
    def test_freshness_and_retry_keep_last_result(self, read, clock):
        agent = SecurityAgent()
        item = component(NGINX, NGINX.image)
        read.side_effect = [[Notice(KEY, "https://nginx.org", "high", None, False)], OSError, []]
        clock.return_value = 0
        with self.assertLogs(level="WARNING"):
            agent.check(item)
            agent.check(item)
            self.assertEqual(read.call_count, 1)
            clock.return_value = INTERVAL
            agent.check(item)
            report = agent.reports(item)[0]
            self.assertTrue(report["failed"])
            self.assertEqual(report["notices"][0]["identifier"], KEY)
            clock.return_value = INTERVAL + RETRY
            agent.check(item)
        self.assertFalse(agent.reports(item)[0]["failed"])
        self.assertEqual(agent.reports(item)[0]["notices"], [])
        self.assertEqual(read.call_count, 3)

    @patch("nexus.security.fetch")
    @patch("nexus.security.time.monotonic")
    def test_summary_separates_uncertainty_and_retains_details(self, clock, read):
        agent = SecurityAgent()
        item = component(NGINX, NGINX.image)
        notices = [
            Notice(f"CVE-2026-{index:04}", "https://nginx.org", "high", None, index >= 11)
            for index in range(16)
        ]
        read.return_value = notices
        clock.return_value = 0
        with self.assertLogs(level="WARNING") as logs:
            agent.check(item)
            clock.return_value = INTERVAL
            read.return_value = list(reversed(notices))
            agent.check(item)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("11 coincidencias por versión · 5 por verificar", logs.output[0])
        self.assertNotIn("CVE-", logs.output[0])
        self.assertEqual(len(agent.reports(item)[0]["notices"]), 16)

    @patch("nexus.security.fetch")
    def test_uncertain_critical_notice_is_visible_without_claiming_a_match(self, read):
        read.return_value = [Notice(KEY, "https://nginx.org", "critical", None, True)]
        with self.assertLogs(level="WARNING") as logs:
            SecurityAgent().check(component(NGINX, NGINX.image))
        self.assertIn("1 por verificar", logs.output[0])
        self.assertIn("crítica", logs.output[0])
        self.assertNotIn("coincidencia", logs.output[0])

    @patch("nexus.security.platform", return_value=[])
    def test_worker_stops_with_panel(self, versions):
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        agent = SecurityAgent()
        item = component(NGINX, NGINX.image)
        with patch.object(agent, "check") as check:
            agent.watch(lambda: {item}, stop)
            check.assert_called_once_with(item)
        stop.wait.assert_called_once_with(10)

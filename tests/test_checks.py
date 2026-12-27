# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Respuestas locales controladas, sin consultar servicios externos."""

import unittest
from dataclasses import replace
from unittest.mock import Mock, call, patch

from nexus.catalog import GITEA, KUMA, NGINX
from nexus.compose import Compose
from nexus.domain import Resources, Status

PROJECT = "nexus-123456abcdef"
IDS = Resources("a" * 64, "b" * 64, "c" * 32)


def response(status, content=b"", mime="text/html"):
    result = Mock(status=status)
    result.read.return_value = content
    result.headers.get_content_type.return_value = mime
    return result


class FunctionalChecks(unittest.TestCase):
    def probe(self, recipe, replies):
        runtime = Compose(PROJECT, recipe)
        record = {
            "State.Status": "running",
            "Config.Image": recipe.image,
            "NetworkSettings.Ports": {
                runtime.binding: [dict(HostIp="127.0.0.1", HostPort="19876")]
            },
        }
        with (
            patch.object(runtime, "_verified", return_value=record),
            patch("nexus.compose.http.client.HTTPConnection") as client,
        ):
            conn = client.return_value
            conn.getresponse.side_effect = replies
            result = runtime.probe(IDS, wait=False)
            self.assertEqual(
                client.call_args_list, [call("127.0.0.1", 19876, timeout=2)] * len(replies)
            )
            self.assertEqual(conn.close.call_count, len(replies))
            requests = [call("GET", recipe.path)]
            if len(replies) == 2:
                requests.append(call("GET", recipe.extra.path))
            self.assertEqual(conn.request.call_args_list, requests)
            return result

    def test_standard_and_failed_base_make_no_extra_requests(self):
        valid = response(200, PROJECT.encode())
        self.assertEqual(self.probe(NGINX, [valid]).status, Status.HEALTHY)
        for first in (response(200, b"other"), response(302), TimeoutError()):
            state = self.probe(replace(NGINX, extended=True), [first])
            self.assertEqual(state.status, Status.FAILED)

    def test_nginx_requires_expected_missing_route_status(self):
        for reply, expected in [
            (response(404), Status.HEALTHY),
            (response(200), Status.DEGRADED),
            (response(302), Status.DEGRADED),
            (TimeoutError(), Status.DEGRADED),
        ]:
            state = self.probe(
                replace(NGINX, extended=True), [response(200, PROJECT.encode()), reply]
            )
            self.assertEqual(state.status, expected)
            self.assertEqual(state.port, 19876)

    def test_html_requires_markers_and_expected_mime(self):
        for recipe in [GITEA, KUMA]:
            check = recipe.extra
            valid = b" ".join(check.markers)
            self.assertTrue(check.accepts(200, "text/html", valid))
            self.assertFalse(check.accepts(200, "text/plain", valid))
            self.assertFalse(check.accepts(302, "text/html", valid))
            self.assertFalse(check.accepts(200, "text/html", valid + b" " * 32768))
            for marker in check.markers:
                self.assertFalse(check.accepts(200, "text/html", valid.replace(marker, b"")))

    def test_bad_dashboard_hides_port_and_discards_body(self):
        first = response(200, b'{"type":"entryPage","entryPage":null}')
        for second in (response(200, b"private"), response(302), TimeoutError()):
            state = self.probe(replace(KUMA, extended=True), [first, second])
            self.assertIsNone(state.port)
            self.assertEqual(state.status, Status.DEGRADED)
            self.assertNotIn("private", repr(state))

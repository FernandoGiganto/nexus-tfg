import json
import os
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .access import Access
from .application import Conflict, Lab, Unavailable
from .domain import Action
from .ollama import diagnose

ROOT = Path(__file__).resolve().parent.parent


def panel(lab: Lab, token: str, port: int) -> ThreadingHTTPServer:
    access = Access(token)
    model = os.environ.get("NEXUS_MODEL")
    inference = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, format: str, *args: object) -> None:
            # La línea de solicitud puede contener credenciales pegadas por error.
            return

        def reply(self, body: object, code: int = 200, mime: str = "application/json") -> None:
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            assets = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript"),
                "/style.css": ("style.css", "text/css"),
            }
            for weight in ["Regular", "Bold"]:
                path = f"fonts/OpenMonoNerd-{weight}.woff2"
                assets["/" + path] = (path, "font/woff2")
            if self.path not in assets:
                return self.reply({}, 404)
            name, mime = assets[self.path]
            self.reply((ROOT / "web" / name).read_bytes(), mime=mime)

        def do_POST(self) -> None:
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if self.headers.get_all("Host") not in [[host] for host in hosts]:
                return self.reply({}, 403)
            if self.headers.get("Origin") != "http://" + self.headers["Host"]:
                return self.reply({}, 403)
            if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
                return self.reply({}, 403)
            auth = self.headers.get("Authorization", "")
            if self.path == "/api/session":
                session = access.redeem(auth)
                if session is None:
                    return self.reply({}, 401)
                return self.reply({"token": session})
            if not access.accepts(auth):
                return self.reply({}, 401)
            if not self.path.startswith("/api/"):
                return self.reply({}, 404)
            action = self.path.removeprefix("/api/")
            try:
                if action == "diagnose":
                    if not model or not inference.acquire(blocking=False):
                        return self.reply({}, 409)
                    try:
                        result = diagnose(lab.state, model)
                    finally:
                        inference.release()
                    return self.reply(result)
                if action != "state":
                    lab.run(Action(action))
                self.reply(dict(asdict(lab.state), model=model))
            except ValueError:
                self.reply({}, 404)
            except Conflict:
                self.reply({}, 409)
            except (Unavailable, OSError):
                self.reply({}, 503)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)

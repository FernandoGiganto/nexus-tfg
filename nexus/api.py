import json
import os
import secrets
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .application import Conflict, Lab, Unavailable
from .domain import Action
from .ollama import diagnose

ROOT = Path(__file__).resolve().parent.parent


def panel(lab: Lab, token: str, port: int) -> ThreadingHTTPServer:
    model = os.environ.get("NEXUS_MODEL")
    inference = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body: object, code: int = 200, mime: str = "application/json") -> None:
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime)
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
            if not secrets.compare_digest(
                self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()
            ):
                return self.reply({}, 401)
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                return self.reply({}, 403)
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

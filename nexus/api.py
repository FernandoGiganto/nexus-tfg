# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path("/app/web")
channel = threading.Lock()


def forward(path: str, authorization: str, body: bytes) -> tuple[int, bytes]:
    message: list[object] = [path, authorization]
    if body:
        try:
            message.append(json.loads(body))
        except (ValueError, RecursionError):
            return 400, b"{}"
    try:
        frame = json.dumps(message).encode() + b"\n"
    except RecursionError:
        return 400, b"{}"
    if len(frame) > 4096:
        return 400, b"{}"
    if not channel.acquire(blocking=False):
        return 409, b"{}"
    try:
        sys.stdout.buffer.write(frame)
        sys.stdout.buffer.flush()
        result = sys.stdin.buffer.readline(1024 * 1024)
        if not result.endswith(b"\n"):
            return 503, b"{}"
        status, body = json.loads(result)
        return int(status), json.dumps(body).encode()
    finally:
        channel.release()


def panel(
    port: int, remote: str | None = None, *, bridge_only: bool = False
) -> ThreadingHTTPServer:
    origins = (
        {remote: "https://" + remote}
        if remote
        else {host: "http://" + host for host in (f"127.0.0.1:{port}", f"localhost:{port}")}
    )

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

        def _via_bridge(self) -> bool:
            # Docker entrega el puerto publicado a la interfaz del puente. El nodo en
            # espacio de usuario puede reenviar otros puertos al bucle interno.
            return not bridge_only or not self.connection.getsockname()[0].startswith("127.")

        def do_GET(self) -> None:
            if not self._via_bridge():
                return self.reply({}, 403)
            if remote and self.headers.get_all("Host") != [remote]:
                return self.reply({}, 403)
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
            self.reply((ROOT / name).read_bytes(), mime=mime)

        def do_POST(self) -> None:
            hosts = self.headers.get_all("Host", [])
            if not self._via_bridge() or len(hosts) != 1 or hosts[0] not in origins:
                return self.reply({}, 403)
            if self.headers.get_all("Origin") != [origins[hosts[0]]]:
                return self.reply({}, 403)
            if remote and self.path == "/api/register":
                return self.reply({}, 403)
            if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
                return self.reply({}, 403)
            if (
                self.headers.get("Transfer-Encoding")
                or len(self.headers.get_all("Content-Length", [])) > 1
            ):
                return self.reply({}, 400)
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self.reply({}, 400)
            if not 0 <= size <= 2048:
                return self.reply({}, 413)
            if size and self.headers.get_content_type() != "application/json":
                return self.reply({}, 415)
            incoming = self.rfile.read(size)
            if len(incoming) != size:
                return self.reply({}, 400)
            code, body = forward(self.path, self.headers.get("Authorization", ""), incoming)
            completed = (
                self.path == "/api/register"
                and code == 200
                and json.loads(body).get("registered") is True
            )
            try:
                self.reply(body, code)
            finally:
                if completed:
                    self.server.shutdown()

    address = ("127.0.0.1", 443) if remote else ("0.0.0.0", 8787)
    return ThreadingHTTPServer(address, Handler)


def verify_isolation() -> None:
    flags = dict(
        line.split(":", 1)
        for line in Path("/proc/self/status").read_text().splitlines()
        if ":" in line
    )
    if (
        os.geteuid() != 65532
        or int(flags["CapEff"], 16) != 0
        or int(flags["NoNewPrivs"]) != 1
        or Path("/var/run/docker.sock").exists()
        or not all(os.statvfs(path).f_flag & os.ST_RDONLY for path in ("/", ROOT, __file__))
    ):
        raise RuntimeError("Panel sin aislamiento suficiente")


if __name__ == "__main__":
    verify_isolation()
    port = int(os.environ["NEXUS_PORT"])
    host = os.getenv("NEXUS_HTTPS_HOST")
    with panel(port, bridge_only=bool(host)) as server:
        if host:
            private = panel(port, host)
            threading.Thread(target=private.serve_forever, daemon=True).start()
        print("ready", flush=True)
        server.serve_forever()

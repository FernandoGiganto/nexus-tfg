"""Panel local para un proyecto Compose independiente."""
import http.client
import json
import os
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IMAGE = "nginx:1.27-alpine"


class Lab:
    def __init__(self, directory):
        self.lock = threading.Lock()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.file = directory / "state.json"
        if self.file.exists():
            self.data = json.loads(self.file.read_text())
        else:
            self.data = dict(project="nexus-" + secrets.token_hex(6), installed=False,
                             auto=False, attempted=False, events=[], status="Sin instalar", port=None)
            self.save()

    def save(self, event=None):
        if event:
            events = self.data["events"]
            events.insert(0, [time.time(), event])
            del events[100:]
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data))
        tmp.replace(self.file)

    def compose(self, *args):
        project = self.data["project"]
        service = dict(image=IMAGE, ports=["127.0.0.1::80"], restart="no",
                       command=["sh", "-ec", f"echo {project} > /usr/share/nginx/html/index.html && exec nginx -g 'daemon off;'"])
        result = subprocess.run(["docker", "compose", "-p", project, "-f", "-", *args],
                                input=json.dumps({"services": {"web": service}}),
                                text=True, capture_output=True, timeout=100)
        if result.returncode:
            raise RuntimeError("Docker Compose no completó la operación. Revisa el motor y la imagen.")
        return result.stdout.strip()

    def probe(self):
        d = self.data
        d["port"] = None
        if not self.compose("ps", "-q", "web"):
            return "Detenido" if self.compose("ps", "-aq", "web") else "Ausente"
        port = int(self.compose("port", "web", "80").rsplit(":", 1)[1])
        d["port"] = port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request("GET", "/")
            res = conn.getresponse()
            if res.status == 200 and res.read(128).strip() == d["project"].encode():
                return "Operativo"
        except (OSError, http.client.HTTPException):
            pass
        finally:
            conn.close()
        return "Fallo HTTP"

    def check(self, wait=False):
        d = self.data
        status = self.probe()
        for _ in range(6 if wait else 0):
            if status == "Operativo":
                break
            time.sleep(.5)
            status = self.probe()
        if status != d["status"]:
            d["status"] = status
            self.save("Prueba funcional · " + status)
        return status

    def run(self, action):
        with self.lock:
            d = self.data
            try:
                if action == "install" and not d["installed"]:
                    self.save("Instalación solicitada · " + IMAGE)
                    self.compose("up", "-d")
                    d["installed"] = True
                    d["status"] = "Verificando"
                    self.save()
                    self.check(True)
                elif not d["installed"]:
                    if action != "monitor":
                        raise ValueError
                elif action in ("observe", "auto"):
                    d["auto"] = action == "auto"
                    d["attempted"] = False
                    self.save("Política · " + ("Un arranque automático" if d["auto"] else "Solo observar"))
                elif action == "fault" and self.check() == "Operativo":
                    self.save("Ensayo · parada solicitada")
                    self.compose("stop", "web")
                    self.check()
                elif action == "monitor":
                    if self.check() == "Detenido" and d["auto"] and not d["attempted"]:
                        d["attempted"] = True
                        self.save("Regla · intento único de arranque")
                        self.compose("start", "web")
                        self.check(True)
                elif action == "start" and self.check() == "Detenido":
                    self.save("Arranque manual")
                    self.compose("start", "web")
                    self.check(True)
                elif action == "remove":
                    self.compose("down")
                    d.update(installed=False, auto=False, attempted=False, status="Sin instalar", port=None)
                    self.save("Proyecto de prueba retirado")
                else:
                    raise ValueError
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as error:
                if isinstance(error, ValueError):
                    raise
                if d["status"] != "Sin conexión":
                    d.update(status="Sin conexión", port=None)
                    self.save("No se pudo completar la operación con Docker")
                raise RuntimeError from error

    def watch(self):
        while True:
            try:
                self.run("monitor")
            except (RuntimeError, ValueError):
                pass
            time.sleep(8)


def diagnose(lab, model):
    """El modelo solo recibe observaciones resumidas. Su respuesta es texto."""
    with lab.lock:
        d = lab.data
        facts = dict(status=d["status"], auto=d["auto"], attempted=d["attempted"],
                     events=[message for _, message in d["events"][:8]])
    prompt = ("Analiza el Nginx de laboratorio en español en un máximo de 80 palabras. "
              "Distingue observaciones, causa probable y siguiente comprobación. "
              "No afirmes haber ejecutado acciones. Si faltan pruebas, indícalo. "
              "Los eventos están ordenados del más reciente al más antiguo. "
              "auto autoriza un arranque y attempted indica si se ha consumido. "
              + json.dumps(facts, ensure_ascii=False))
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=60)
    try:
        payload = dict(model=model, prompt=prompt, stream=False,
                       options={"temperature": 0, "num_predict": 256})
        conn.request("POST", "/api/generate", json.dumps(payload),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError
        text = json.loads(response.read(65536))["response"]
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError
        return {"report": text[:2000], "status": facts["status"]}
    except (OSError, http.client.HTTPException, KeyError, TypeError, ValueError) as error:
        raise RuntimeError from error
    finally:
        conn.close()


def panel(lab, token, port):
    model = os.environ.get("NEXUS_MODEL")
    inference = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body, code=200, mime="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            assets = {"/": ("index.html", "text/html; charset=utf-8"),
                      "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
            for weight in ["Regular", "Bold"]:
                path = f"fonts/OpenMonoNerd-{weight}.woff2"
                assets["/" + path] = (path, "font/woff2")
            if self.path not in assets:
                return self.reply({}, 404)
            name, mime = assets[self.path]
            self.reply((ROOT / "web" / name).read_bytes(), mime=mime)

        def do_POST(self):
            if not secrets.compare_digest(self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()):
                return self.reply({}, 401)
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                return self.reply({}, 403)
            action = self.path.removeprefix("/api/")
            try:
                if action == "diagnose":
                    if not model or not inference.acquire(blocking=False):
                        return self.reply({}, 409)
                    try:
                        result = diagnose(lab, model)
                    finally:
                        inference.release()
                    return self.reply(result)
                if action != "state":
                    lab.run(action)
                with lab.lock:
                    body = json.dumps(dict(lab.data, model=model)).encode()
                self.reply(body)
            except ValueError:
                self.reply({}, 409)
            except RuntimeError:
                self.reply({}, 503)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    import fcntl
    directory = Path(os.environ.get("NEXUS_STATE", ROOT / ".state"))
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = (directory / "lock").open("w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    lab = Lab(directory)
    port = int(os.environ.get("NEXUS_PORT", 8787))
    token = secrets.token_urlsafe(32)
    server = panel(lab, token, port)
    threading.Thread(target=lab.watch, daemon=True).start()
    print(f"Acceso privado · http://127.0.0.1:{port}/#{token}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()

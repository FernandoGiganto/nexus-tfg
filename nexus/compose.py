import http.client
import json
import subprocess
import time

from .application import Unavailable
from .domain import Observation, Status

IMAGE = "nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10"


class Compose:
    def __init__(self, project: str):
        self.project = project
        service = dict(
            image=IMAGE,
            ports=["127.0.0.1::8080"],
            restart="no",
            user="101:101",
            read_only=True,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            mem_limit="64m",
            pids_limit=32,
            tmpfs=["/tmp:rw,noexec,nosuid,nodev,size=8m,mode=1777"],
            entrypoint=["sh", "-ec"],
            command=[
                """printf '%s' "$0" > /tmp/index.html
cat >/tmp/nginx.conf <<'CONF'
pid /tmp/nginx.pid;
error_log stderr;
events { worker_connections 128; }
http {
    access_log off;
    client_body_temp_path /tmp/body;
    proxy_temp_path /tmp/proxy;
    fastcgi_temp_path /tmp/fastcgi;
    uwsgi_temp_path /tmp/uwsgi;
    scgi_temp_path /tmp/scgi;
    server { listen 8080; root /tmp; location / { return 404; }
             location = / { try_files /index.html =404; } }
}
CONF
exec nginx -c /tmp/nginx.conf -g 'daemon off;'""",
                project,
            ],
        )
        self.template = json.dumps({"services": {"web": service}})

    def _call(self, *args: str) -> str:
        try:
            result = subprocess.run(
                ["docker", "compose", "-p", self.project, "-f", "-", *args],
                input=self.template,
                text=True,
                capture_output=True,
                timeout=100,
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise Unavailable from error
        return result.stdout.strip()

    def install(self) -> None:
        self._call("up", "-d")

    def start(self) -> None:
        self._call("start", "web")

    def stop(self) -> None:
        self._call("stop", "web")

    def remove(self) -> None:
        self._call("down")

    def probe(self, *, wait: bool) -> Observation:
        result = self._observe()
        for _ in range(6 if wait else 0):
            if result.status is Status.HEALTHY:
                break
            time.sleep(0.5)
            result = self._observe()
        return result

    def _observe(self) -> Observation:
        if not self._call("ps", "-q", "web"):
            return Observation(Status.STOPPED if self._call("ps", "-aq", "web") else Status.MISSING)
        try:
            # También se admiten instalaciones anteriores al cambio de puerto.
            bindings = self._call("ps", "--format", "json", "web")
            record = json.loads(bindings)
            if isinstance(record, list):
                record = record[0]
            ports = [
                item["PublishedPort"]
                for item in record["Publishers"]
                if item["URL"] == "127.0.0.1" and item["TargetPort"] in (80, 8080)
            ]
            if len(ports) != 1:
                raise Unavailable
            port = int(ports[0])
        except (ValueError, IndexError, TypeError, KeyError) as error:
            raise Unavailable from error
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request("GET", "/")
            response = conn.getresponse()
            if response.status == 200 and response.read(128).strip() == self.project.encode():
                return Observation(Status.HEALTHY, port)
        except (OSError, http.client.HTTPException):
            return Observation(Status.FAILED, port)
        finally:
            conn.close()
        return Observation(Status.FAILED, port)

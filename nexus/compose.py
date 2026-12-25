import http.client
import json
import subprocess
import time

from .application import Unavailable
from .domain import Observation, Status

IMAGE = "nginx:1.27-alpine"


class Compose:
    def __init__(self, project: str):
        self.project = project
        service = dict(
            image=IMAGE,
            ports=["127.0.0.1::80"],
            restart="no",
            command=[
                "sh",
                "-ec",
                "echo \"$0\" > /usr/share/nginx/html/index.html && exec nginx -g 'daemon off;'",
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
            port = int(self._call("port", "web", "80").rsplit(":", 1)[1])
        except (ValueError, IndexError) as error:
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

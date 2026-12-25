import http.client
import json
import secrets
import time
from typing import Any

from .application import OwnershipError
from .docker_resources import INSTANCE, Inventory, docker, require
from .domain import Observation, Resources, Status

IMAGE = "nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10"


class Compose:
    def __init__(self, project: str):
        self.inventory = Inventory(project)
        self.project = project

    def _service(self) -> dict[str, Any]:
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
                self.project,
            ],
        )
        return service

    def template(self, instance: str | None) -> str:
        service = self._service()
        config: dict[str, Any] = {"services": {"web": service}}
        if instance is not None:
            service["labels"] = {INSTANCE: instance}
            config["networks"] = {"default": {"labels": {INSTANCE: instance}}}
        return json.dumps(config)

    def create(self) -> Resources:
        self.inventory.check_empty()
        instance = secrets.token_hex(16)
        docker(
            "compose",
            "-p",
            self.project,
            "-f",
            "-",
            "create",
            "--no-recreate",
            "web",
            template=self.template(instance),
        )
        resources = self.inventory.discover(instance)
        require(self._verified(resources) is not None)
        return resources

    def legacy_candidate(self) -> Resources:
        candidate = self.inventory.discover(None)
        require(self._verified(candidate) is not None)
        return candidate

    def _verified(self, resources: Resources) -> dict[str, Any] | None:
        record = self.inventory.container(resources)
        if record is None:
            return None
        service = self._service()
        require(record.get("Config.Image") == IMAGE)
        require(record.get("Config.User") == service["user"])
        require(record.get("Config.Cmd") == service["command"])
        require(record.get("Config.Entrypoint") == service["entrypoint"])
        require(record.get("HostConfig.ReadonlyRootfs") is True)
        require(record.get("HostConfig.Privileged") is False)
        require(record.get("HostConfig.CapDrop") == ["ALL"])
        require(record.get("HostConfig.RestartPolicy.Name") == "no")
        require(record.get("HostConfig.SecurityOpt") == service["security_opt"])
        for field in ("HostConfig.Binds", "HostConfig.CapAdd", "Mounts"):
            require(field in record and record[field] in (None, []))
        require(
            record.get("HostConfig.PortBindings")
            == {"8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": ""}]}
        )
        return record

    def start(self, resources: Resources) -> None:
        record = self._verified(resources)
        require(record is not None and record.get("State.Status") in ("created", "exited"))
        docker("container", "start", resources.container)

    def stop(self, resources: Resources) -> None:
        record = self._verified(resources)
        require(record is not None and record.get("State.Status") == "running")
        docker("container", "stop", resources.container)

    def remove(self, resources: Resources) -> None:
        record = self._verified(resources)
        if record is not None:
            if record.get("State.Status") == "running":
                docker("container", "stop", resources.container)
                record = self._verified(resources)
            require(record is not None and record.get("State.Status") in ("created", "exited"))
            docker("container", "rm", resources.container)
        require(not self.inventory.members("container"))
        if self.inventory.members("network"):
            self.inventory.check_network(resources, empty=True)
            docker("network", "rm", resources.network)
        self.inventory.check_empty()

    def probe(self, resources: Resources, *, wait: bool) -> Observation:
        result = self._observe(resources)
        for _ in range(6 if wait else 0):
            if result.status is Status.HEALTHY:
                break
            time.sleep(0.5)
            result = self._observe(resources)
        return result

    def _observe(self, resources: Resources) -> Observation:
        record = self._verified(resources)
        if record is None:
            return Observation(Status.MISSING)
        if record.get("State.Status") in ("created", "exited"):
            return Observation(Status.STOPPED)
        require(record.get("State.Status") == "running")
        try:
            bindings = record["NetworkSettings.Ports"]
            published = [key for key, value in bindings.items() if value]
            require(published == ["8080/tcp"])
            [endpoint] = bindings["8080/tcp"]
            require(endpoint["HostIp"] == "127.0.0.1")
            port = int(endpoint["HostPort"])
            require(1024 <= port <= 65535)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            raise OwnershipError from error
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

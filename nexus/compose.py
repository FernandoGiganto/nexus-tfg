# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import http.client
import json
import secrets
import time
from typing import Any

from . import gitea
from .application import FirstLogin, OwnershipError
from .catalog import GITEA, KUMA, MAX_HTML_BYTES, NGINX, Recipe, matches
from .docker_resources import INSTANCE, Inventory, docker, require
from .domain import Observation, Resources, Status
from .volume import DataVolume

IMAGE = NGINX.image


class Compose:
    def __init__(self, project: str, recipe: Recipe = NGINX):
        self.inventory = Inventory(project)
        self.project = project
        self.recipe = recipe
        self.volume = DataVolume(project, recipe.data_path) if recipe.data_path else None
        self.binding = f"{recipe.port}/tcp"

    def _service(self) -> dict[str, Any]:
        service: dict[str, Any] = dict(
            image=self.recipe.image,
            ports=[f"127.0.0.1::{self.recipe.port}"],
            restart="no",
            user=self.recipe.user,
            read_only=True,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            mem_limit=f"{self.recipe.memory_mb}m",
            pids_limit=self.recipe.processes,
            tmpfs=["/tmp:rw,noexec,nosuid,nodev,size=8m,mode=1777"],
        )
        if self.volume:
            service["volumes"] = [dict(type="volume", source="data", target=self.volume.target)]
        if self.recipe.upstream == GITEA.upstream:
            service.update(gitea.settings())
            return service
        if self.recipe.upstream == KUMA.upstream:
            service.update(
                entrypoint=["/usr/bin/dumb-init", "--"],
                command=["node", "server/server.js"],
                environment={"UPTIME_KUMA_DB_TYPE": "sqlite"},
            )
            return service
        require(self.recipe.upstream == NGINX.upstream)
        service.update(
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
        if self.volume:
            config["volumes"] = {"data": {"external": True, "name": self.volume.name}}
        if instance is not None:
            service["labels"] = {INSTANCE: instance}
            config["networks"] = {"default": {"labels": {INSTANCE: instance}}}
        return json.dumps(config)

    def create(self, retained: str | None = None) -> Resources:
        self.inventory.check_empty()
        require(not retained or self.volume is not None)
        instance = secrets.token_hex(16)
        template = self.template(instance)
        if self.volume and retained is None:
            # Una descarga fallida no debe dejar un volumen nuevo sin registrar.
            docker(
                "compose",
                "-p",
                self.project,
                "-f",
                "-",
                "pull",
                "--policy",
                "missing",
                "web",
                template=template,
            )
        volume_key = self.volume.prepare(retained) if self.volume else None
        docker(
            "compose",
            "-p",
            self.project,
            "-f",
            "-",
            "create",
            "--no-recreate",
            "web",
            template=template,
        )
        resources = self.inventory.discover(instance, volume_key)
        require(self._verified(resources) is not None)
        return resources

    def legacy_candidate(self) -> Resources:
        require(self.recipe == NGINX)
        candidate = self.inventory.discover(None)
        require(self._verified(candidate) is not None)
        return candidate

    def _verified(self, resources: Resources) -> dict[str, Any] | None:
        record = self.inventory.container(resources)
        if self.volume:
            self.volume.verify(
                resources.volume, resources.container if record is not None else None
            )
        else:
            require(resources.volume is None)
        if record is None:
            return None
        service = self._service()
        image = record.get("Config.Image")
        require(isinstance(image, str) and self.recipe.accepts(image))
        require(record.get("Config.User") == service["user"])
        require("Config.Cmd" in record and record["Config.Cmd"] == service["command"])
        require(record.get("Config.Entrypoint") == service["entrypoint"])
        require(record.get("HostConfig.Memory") == self.recipe.memory_mb * 1024 * 1024)
        require(record.get("HostConfig.PidsLimit") == self.recipe.processes)
        require(record.get("HostConfig.ReadonlyRootfs") is True)
        require(record.get("HostConfig.Privileged") is False)
        require(record.get("HostConfig.CapDrop") == ["ALL"])
        require(record.get("HostConfig.RestartPolicy.Name") == "no")
        require(record.get("HostConfig.SecurityOpt") == service["security_opt"])
        require("HostConfig.CapAdd" in record and record["HostConfig.CapAdd"] in (None, []))
        require("Mounts" in record and "HostConfig.Binds" in record)
        if self.volume:
            self.volume.check_mount(record["Mounts"], record["HostConfig.Binds"])
        else:
            require(record["Mounts"] in (None, []) and record["HostConfig.Binds"] in (None, []))
        require(
            record.get("HostConfig.PortBindings")
            == {self.binding: [{"HostIp": "127.0.0.1", "HostPort": ""}]}
        )
        return record

    def provision(self, resources: Resources) -> FirstLogin | None:
        if self.recipe.upstream != GITEA.upstream:
            return None
        record = self._verified(resources)
        require(record is not None and record.get("State.Status") == "running")
        return gitea.provision(resources.container)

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
        for _ in range(self.recipe.retries if wait else 0):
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
            return Observation(Status.STOPPED, image=record["Config.Image"])
        require(record.get("State.Status") == "running")
        try:
            bindings = record["NetworkSettings.Ports"]
            published = [key for key, value in bindings.items() if value]
            require(published == [self.binding])
            [endpoint] = bindings[self.binding]
            require(endpoint["HostIp"] == "127.0.0.1")
            port = int(endpoint["HostPort"])
            require(1024 <= port <= 65535)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            raise OwnershipError from error
        if not self._check_http(port, extra=False):
            status = Status.FAILED
        elif self.recipe.extended and not self._check_http(port, extra=True):
            status = Status.DEGRADED
        else:
            status = Status.HEALTHY
        if self.recipe.persistent and status is not Status.HEALTHY:
            return Observation(status, None, record["Config.Image"])
        return Observation(status, port, record["Config.Image"])

    def _check_http(self, port: int, *, extra: bool) -> bool:
        check = self.recipe.extra
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        try:
            conn.request("GET", check.path if extra else self.recipe.path)
            response = conn.getresponse()
            if extra:
                read_html = check.markers and response.status == check.status
                body = response.read(MAX_HTML_BYTES + 1) if read_html else b""
                return check.accepts(response.status, response.headers.get_content_type(), body)
            return response.status == 200 and matches(
                self.recipe, self.project, response.read(1025)
            )
        except (OSError, http.client.HTTPException):
            return False
        finally:
            conn.close()

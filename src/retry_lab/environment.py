"""Own the disposable local Docker services and their private connection data."""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

import aio_pika
import psycopg


_OWNER = "systems.nxus.retry-lab.owner"
_COMPOSE_LABEL = "com.docker.compose."
_PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
_RESOURCE_ID = re.compile(r"[a-f0-9]{64}")
_DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
_SERVICES = {"rabbitmq": 5672, "postgres": 5432}
_USER_KEYS = ("RABBITMQ_DEFAULT_USER", "POSTGRES_USER")
_SECRET_KEYS = ("RETRY_LAB_OWNER_TOKEN", "RABBITMQ_DEFAULT_PASS", "POSTGRES_PASSWORD")
_FINGERPRINT = "RETRY_LAB_DOCKER_HOST_FINGERPRINT"
_STATE_KEYS = frozenset((*_USER_KEYS, *_SECRET_KEYS, _FINGERPRINT))


class EnvironmentError(RuntimeError):
    """A safe diagnostic about project ownership, configuration, or Docker."""


class EnvironmentTimeout(EnvironmentError):
    """A bounded environment phase ended before confirmation."""


@dataclass(frozen=True)
class LabEndpoints:
    project: str
    amqp_port: int
    db_port: int
    amqp_url: str = field(repr=False)
    db_dsn: str = field(repr=False)
    images: dict[str, dict[str, str]]

    def public_summary(self) -> str:
        return (
            f"Owned project {self.project} is ready. "
            f"RabbitMQ 127.0.0.1:{self.amqp_port} and PostgreSQL 127.0.0.1:{self.db_port}."
        )


@dataclass(frozen=True)
class ResetScope:
    project: str
    containers: tuple[str, ...]
    networks: tuple[str, ...]
    volumes: tuple[str, ...]


@dataclass(frozen=True)
class _Resource:
    kind: str
    key: str
    name: str
    data: dict


class _Deadline:
    def __init__(self, phase: str, seconds: float):
        self.phase = phase
        self.end = time.monotonic() + seconds

    def remaining(self) -> float:
        seconds = self.end - time.monotonic()
        if seconds <= 0:
            raise self.expired()
        return seconds

    def expired(self) -> EnvironmentTimeout:
        return EnvironmentTimeout(
            f"Local {self.phase} deadline expired. Check Docker and reset this exact project if needed."
        )


def _socket(endpoint: str) -> Path:
    if not endpoint.startswith("unix:///"):
        raise EnvironmentError("Docker must use a local Unix socket.")
    try:
        return Path(endpoint.removeprefix("unix://")).resolve(strict=True)
    except (OSError, RuntimeError):
        raise EnvironmentError("The configured local Docker socket is unavailable.") from None


class _Docker:
    def __init__(self, root: Path, deadline: _Deadline):
        self.root = root
        self.deadline = deadline
        requested_host = os.environ.get("DOCKER_HOST")
        if requested_host and not requested_host.startswith("unix:///"):
            raise EnvironmentError("Docker must use a local Unix socket.")
        self.binary = shutil.which("docker")
        if not self.binary:
            desktop = Path("/Applications/Docker.app/Contents/Resources/bin/docker")
            self.binary = str(desktop) if desktop.is_file() else None
        if not self.binary:
            raise EnvironmentError("Docker is required. Make the local Docker CLI available.")
        # Inherited Docker, Compose, service, and project variables cannot override this invocation.
        self.env = {key: os.environ[key] for key in ("HOME", "PATH") if key in os.environ}
        self.env["COMPOSE_DISABLE_ENV_FILE"] = "1"
        context = self.run("context", "show").strip()
        if not context or os.environ.get("DOCKER_CONTEXT", context) != context:
            raise EnvironmentError("The requested Docker context differs from the selected local context.")
        [configured] = self.records("context", "inspect", context, count=1)
        endpoint = configured.get("Endpoints", {}).get("docker", {}).get("Host", "")
        socket_path = _socket(endpoint)
        if requested_host and _socket(requested_host) != socket_path:
            raise EnvironmentError("DOCKER_HOST differs from the selected local Docker context.")
        if not socket_path.is_socket():
            raise EnvironmentError("The configured local Docker endpoint is not a Unix socket.")
        self.host = f"unix://{socket_path}"
        self.fingerprint = hashlib.sha256(os.fsencode(root) + b"\0" + os.fsencode(self.host)).hexdigest()

    def run(self, *args: str) -> str:
        host = ["--host", self.host] if hasattr(self, "host") else []
        try:
            result = subprocess.run(
                [self.binary, *host, *args],
                cwd=self.root,
                env=self.env,
                timeout=self.deadline.remaining(),
                check=False,
                capture_output=True,
                text=True,
            )
        except subprocess.TimeoutExpired:
            raise self.deadline.expired() from None
        except OSError:
            raise EnvironmentError(f"Docker could not run during local {self.deadline.phase}.") from None
        if result.returncode:
            # Docker errors and inspection output may include environment values or private paths.
            if "deadline exceeded" in result.stderr.lower() or "wait timeout" in result.stderr.lower():
                raise self.deadline.expired()
            raise EnvironmentError(
                f"Docker could not complete local {self.deadline.phase}. "
                "Check Docker, the pinned local images, and the selected project."
            )
        return result.stdout

    def records(self, *args: str, count: int) -> list[dict]:
        try:
            results = json.loads(self.run(*args))
        except ValueError:
            results = None
        if not isinstance(results, list) or len(results) != count or not all(
            isinstance(item, dict) for item in results
        ):
            raise EnvironmentError("Docker returned unexpected inspection data.")
        return results

    def compose_up(self, project: str, config_path: Path) -> None:
        self.run(
            "compose",
            "--project-directory", str(self.root),
            "--file", str(self.root / "compose.yaml"),
            "--project-name", project,
            "--profile", "lab",
            "--env-file", str(config_path),
            "up", "--detach", "--pull", "never", "--no-build", "--no-recreate", "--wait",
            "--wait-timeout", str(max(1, math.ceil(self.deadline.remaining()))),
        )

    def list_keys(self, kind: str, resource_filter: str) -> set[str]:
        if kind == "container":
            options = ["--all", "--no-trunc"]
        elif kind == "network":
            options = ["--no-trunc"]
        else:
            options = []
        key_format = "{{.Name}}" if kind == "volume" else "{{.ID}}"
        return set(self.run(kind, "ls", *options, "--filter", resource_filter, "--format", key_format).split())

    def inspect(self, kind: str, keys: set[str]) -> list[_Resource]:
        if not keys:
            return []
        results = self.records(kind, "inspect", *sorted(keys), count=len(keys))
        inspected = []
        for data in results:
            name = data.get("Name", "").lstrip("/")
            key = name if kind == "volume" else data.get("Id", "")
            if key not in keys or (kind != "volume" and not _RESOURCE_ID.fullmatch(key)) or not name:
                raise EnvironmentError("Docker returned unexpected resource identities.")
            inspected.append(_Resource(kind, key, name, data))
        if {resource.key for resource in inspected} != keys:
            raise EnvironmentError("Docker resource identities changed during inspection.")
        return inspected

    def remove(self, resource: _Resource) -> None:
        flags = ["--force"] if resource.kind == "container" else []
        self.run(resource.kind, "rm", *flags, resource.key)


def _expected(project: str) -> dict[str, dict[str, str]]:
    return {
        "container": {f"{project}-{service}-1": service for service in _SERVICES},
        "network": {f"{project}_lab": "lab"},
        "volume": {f"{project}_{service}-data": f"{service}-data" for service in _SERVICES},
    }


def _scan(docker: _Docker, project: str) -> list[_Resource]:
    resources = []
    for kind, names in _expected(project).items():
        keys = docker.list_keys(kind, f"label={_COMPOSE_LABEL}project={project}")
        for name in names:
            prefix = "/?" if kind == "container" else ""
            keys.update(docker.list_keys(kind, f"name=^{prefix}{re.escape(name)}$"))
        resources.extend(docker.inspect(kind, keys))
    return resources


def _prove_ownership(resources: list[_Resource], docker: _Docker, project: str, token: str) -> None:
    expected = _expected(project)
    container_ids = {resource.key for resource in resources if resource.kind == "container"}
    network_ids = {resource.name: resource.key for resource in resources if resource.kind == "network"}
    for resource in resources:
        if resource.kind == "container":
            labels = resource.data.get("Config", {}).get("Labels") or {}
            role = "service"
        else:
            labels = resource.data.get("Labels") or {}
            role = resource.kind
        if (
            resource.name not in expected[resource.kind]
            or labels.get(_OWNER) != token
            or labels.get(f"{_COMPOSE_LABEL}project") != project
            or labels.get(f"{_COMPOSE_LABEL}{role}") != expected[resource.kind][resource.name]
            or (resource.kind == "container" and labels.get(f"{_COMPOSE_LABEL}oneoff", "").lower() != "false")
        ):
            raise EnvironmentError(f"Cannot verify exact {resource.kind} ownership for project {project}.")
        if resource.kind == "container":
            settings = resource.data.get("NetworkSettings") or {}
            attachments = settings.get("Networks") or {}
            # Docker can list a known network before a newly created container is attached.
            state = resource.data.get("State") or {}
            pending = state.get("Status") == "created" and state.get("Running") is False
            for name, network in attachments.items():
                owned_id = network_ids.get(name)
                attached_id = network.get("NetworkID")
                if not owned_id or (attached_id != owned_id and not (pending and not attached_id)):
                    raise EnvironmentError(f"Cannot verify local network ownership for project {project}.")
        elif resource.kind == "network":
            attachments = set(resource.data.get("Containers") or {})
            if not attachments <= container_ids:
                raise EnvironmentError(f"Network ownership for {project} includes another project's attachment.")
        elif resource.kind == "volume":
            volume = resource.data
            users = docker.list_keys("container", f"volume={resource.name}")
            if not users <= container_ids or volume.get("Driver") != "local" or volume.get("Options"):
                raise EnvironmentError(f"Cannot verify local volume ownership for project {project}.")


def _read_state(config: Path, docker: _Docker) -> dict[str, str]:
    try:
        fd = os.open(config, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, encoding="utf-8") as file:
            metadata = os.fstat(file.fileno())
            if (
                not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid()
                or stat.S_IMODE(metadata.st_mode) != 0o600 or metadata.st_size > 2048
            ):
                raise ValueError
            lines = file.read().splitlines()
            values = dict(line.split("=", 1) for line in lines)
    except (OSError, UnicodeError, ValueError):
        raise EnvironmentError("The lab project has no valid private ownership configuration.") from None
    if (
        values.keys() != _STATE_KEYS or len(lines) != len(_STATE_KEYS)
        or any(not re.fullmatch(r"lab_[a-f0-9]{16}", values[key]) for key in _USER_KEYS)
        or any(not re.fullmatch(r"[a-f0-9]{48}", values[key]) for key in _SECRET_KEYS)
    ):
        raise EnvironmentError("The lab project's private ownership configuration is invalid.")
    if not secrets.compare_digest(values[_FINGERPRINT], docker.fingerprint):
        raise EnvironmentError("The lab project belongs to a different checkout or local Docker context.")
    return values


def _write_state(config: Path, docker: _Docker) -> dict[str, str]:
    values = {key: f"lab_{secrets.token_hex(8)}" for key in _USER_KEYS}
    values.update({key: secrets.token_hex(24) for key in _SECRET_KEYS})
    values[_FINGERPRINT] = docker.fingerprint
    try:
        fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            for key, value in values.items():
                file.write(f"{key}={value}\n")
            file.flush()
            os.fsync(file.fileno())
    except OSError:
        raise EnvironmentError("Could not create fresh private lab project configuration.") from None
    return values


def _endpoints(
    project: str, docker: _Docker, resources: list[_Resource], credentials: dict[str, str]
) -> LabEndpoints:
    expected = _expected(project)
    if {(r.kind, r.name) for r in resources} != {
        (kind, name) for kind, names in expected.items() for name in names
    }:
        raise EnvironmentError(f"Local project {project} is incomplete. Reset it before starting again.")
    network_id = next(resource.key for resource in resources if resource.kind == "network")
    ports = {}
    images = {}
    for resource in resources:
        if resource.kind != "container":
            continue
        service = expected["container"][resource.name]
        inspect = resource.data
        state = inspect.get("State", {})
        if not state.get("Running") or state.get("Health", {}).get("Status") != "healthy":
            raise EnvironmentError(f"The owned {service} service is not healthy. Check Docker readiness.")
        settings = inspect.get("NetworkSettings", {})
        networks = settings.get("Networks") or {}
        expected_mount = f"{project}_{service}-data"
        mounts = {(mount.get("Type"), mount.get("Name")) for mount in inspect.get("Mounts", [])}
        if (
            set(networks) != {f"{project}_lab"}
            or networks[f"{project}_lab"].get("NetworkID") != network_id
            or mounts != {("volume", expected_mount)}
        ):
            raise EnvironmentError(f"Cannot verify local network or volume ownership for {service}.")
        bindings = {
            port: binding for port, binding in (settings.get("Ports") or {}).items() if binding
        }
        target = f"{_SERVICES[service]}/tcp"
        try:
            [binding] = bindings[target]
            port = int(binding["HostPort"])
        except (KeyError, ValueError, TypeError):
            raise EnvironmentError(f"The owned {service} has no single loopback binding.") from None
        if set(bindings) != {target} or binding.get("HostIp") != "127.0.0.1" or not 0 < port <= 65535:
            raise EnvironmentError(f"The owned {service} has an unexpected loopback binding.")
        ports[service] = port
        images[service] = _image_identity(docker, inspect)

    return LabEndpoints(
        project=project,
        amqp_port=ports["rabbitmq"],
        db_port=ports["postgres"],
        amqp_url=(
            f"amqp://{credentials['RABBITMQ_DEFAULT_USER']}:{credentials['RABBITMQ_DEFAULT_PASS']}"
            f"@127.0.0.1:{ports['rabbitmq']}/"
        ),
        db_dsn=(
            f"postgresql://{credentials['POSTGRES_USER']}:{credentials['POSTGRES_PASSWORD']}"
            f"@127.0.0.1:{ports['postgres']}/retry_lab"
            "?hostaddr=127.0.0.1&sslmode=disable&gssencmode=disable"
        ),
        images=images,
    )


def _image_identity(docker: _Docker, container: dict) -> dict[str, str]:
    reference = container.get("Config", {}).get("Image", "")
    pin = reference.rpartition("@")[2]
    image_id = container.get("Image", "")
    if not (_DIGEST.fullmatch(pin) and _DIGEST.fullmatch(image_id)):
        raise EnvironmentError("Cannot verify the pinned image of an owned service.")
    [image] = docker.records("image", "inspect", image_id, count=1)
    repo_digests = image.get("RepoDigests") or []
    os_name = image.get("Os")
    architecture = image.get("Architecture")
    if not os_name or not architecture or image.get("Id") != image_id or not any(
        digest.rpartition("@")[2] == pin for digest in repo_digests
    ):
        raise EnvironmentError("Cannot verify the digest or platform of an owned service image.")
    return {"reference": reference, "image_id": image_id, "platform": f"{os_name}/{architecture}"}


def _probe_connections(endpoints: LabEndpoints, timeout: float) -> None:
    async def check() -> None:
        connection = await aio_pika.connect(endpoints.amqp_url)
        await connection.close()
        async with await psycopg.AsyncConnection.connect(endpoints.db_dsn) as database:
            cursor = await database.execute("SELECT current_database()")
            if await cursor.fetchone() != ("retry_lab",):
                raise EnvironmentError("The owned database returned an unexpected database name.")

    asyncio.run(asyncio.wait_for(check(), timeout))


class LabEnvironment:
    def __init__(self, root: Path, *, startup_timeout: float = 60, teardown_timeout: float = 15):
        self.root = Path(root).resolve()
        self.state = self.root / ".env.retry-lab"
        self.startup_timeout = startup_timeout
        self.teardown_timeout = teardown_timeout

    def _config(self, project: str) -> Path:
        if not _PROJECT.fullmatch(project):
            raise EnvironmentError("Use a local project slug of 1–40 lowercase letters, digits, dashes, or underscores.")
        return self.state / f"{project}.env"

    @staticmethod
    def _private_directory(path: Path, *, create: bool) -> None:
        try:
            if create:
                path.mkdir(mode=0o700, exist_ok=True)
            metadata = path.lstat()
            if (
                not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid()
                or stat.S_IMODE(metadata.st_mode) != 0o700
            ):
                raise OSError
        except OSError:
            raise EnvironmentError("The lab has no accessible private ownership directory.") from None

    @staticmethod
    @contextmanager
    def _lock(path: Path, project: str) -> Iterator[None]:
        try:
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        except OSError:
            raise EnvironmentError("Could not open the private lab project lock.") from None
        try:
            metadata = os.fstat(fd)
            if (
                not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid()
                or stat.S_IMODE(metadata.st_mode) != 0o600
            ):
                raise EnvironmentError("Could not verify the private lab project lock.")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise EnvironmentError(f"Project {project} has another environment operation in progress.") from None
            yield
        finally:
            os.close(fd)

    @contextmanager
    def _operation(self, project: str, deadline: _Deadline) -> Iterator[_Docker]:
        docker = _Docker(self.root, deadline)
        # The daemon, project name and UID are shared across checkouts and shell TMPDIR values.
        runtime = Path("/tmp") / f"nxus-retry-lab-{os.getuid()}"
        self._private_directory(runtime, create=True)
        lock_key = hashlib.sha256(f"{docker.host}\0{project}".encode()).hexdigest()
        with self._lock(runtime / f"{lock_key}.lock", project):
            with tempfile.TemporaryDirectory(prefix="docker-", dir=runtime) as config:
                # Compose needs the platform plugin, but must not load operator proxy or auth settings.
                cli_plugins = Path(config) / "cli-plugins"
                desktop_plugin = Path("/Applications/Docker.app/Contents/Resources/cli-plugins/docker-compose")
                home = docker.env.get("HOME")
                user_plugin = Path(home) / ".docker/cli-plugins/docker-compose" if home else None
                plugin = desktop_plugin if desktop_plugin.is_file() else user_plugin
                if plugin is not None and plugin.is_file():
                    cli_plugins.mkdir(mode=0o700)
                    (cli_plugins / "docker-compose").symlink_to(plugin)
                docker.env["DOCKER_CONFIG"] = config
                yield docker

    @staticmethod
    def _ready(docker: _Docker, project: str, credentials: dict[str, str]) -> LabEndpoints:
        resources = _scan(docker, project)
        _prove_ownership(resources, docker, project, credentials["RETRY_LAB_OWNER_TOKEN"])
        endpoints = _endpoints(project, docker, resources, credentials)
        while True:
            try:
                _probe_connections(endpoints, min(5, docker.deadline.remaining()))
                return endpoints
            except (aio_pika.exceptions.AMQPException, psycopg.Error, OSError):
                time.sleep(min(0.2, docker.deadline.remaining()))

    def start(self, project: str) -> LabEndpoints:
        config = self._config(project)
        with self._operation(project, _Deadline("service readiness", self.startup_timeout)) as docker:
            if config.exists() or _scan(docker, project):
                raise EnvironmentError(f"Project {project} cannot be proven fresh. Choose a new name or reset it.")
            self._private_directory(self.state, create=True)
            credentials = _write_state(config, docker)
            docker.compose_up(project, config)
            return self._ready(docker, project, credentials)

    def get(self, project: str) -> LabEndpoints:
        config = self._config(project)
        self._private_directory(self.state, create=False)
        with self._operation(project, _Deadline("service readiness", self.startup_timeout)) as docker:
            return self._ready(docker, project, _read_state(config, docker))

    def reset(
        self, project: str, confirm: str, *, on_scope: Callable[[ResetScope], None] | None = None
    ) -> ResetScope:
        config = self._config(project)
        if confirm != project:
            raise EnvironmentError("Reset requires an exact project-name confirmation.")
        self._private_directory(self.state, create=False)
        with self._operation(project, _Deadline("teardown", self.teardown_timeout)) as docker:
            credentials = _read_state(config, docker)
            token = credentials["RETRY_LAB_OWNER_TOKEN"]
            resources = _scan(docker, project)
            _prove_ownership(resources, docker, project, token)
            by_kind = {
                kind: tuple(sorted(resource.name for resource in resources if resource.kind == kind))
                for kind in ("container", "network", "volume")
            }
            scope = ResetScope(project, by_kind["container"], by_kind["network"], by_kind["volume"])
            if on_scope is not None:
                on_scope(scope)

            # Container and network identifiers are stable. A volume is identified by exact
            # name, so inspect its ownership again immediately before deleting it.
            for resource in resources:
                if resource.kind == "volume":
                    [_fresh] = docker.inspect("volume", {resource.key})
                    _prove_ownership([_fresh], docker, project, token)
                docker.remove(resource)
            if _scan(docker, project):
                raise EnvironmentError(f"Could not confirm completed local teardown for project {project}.")
            config.unlink()
            return scope

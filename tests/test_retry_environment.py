import asyncio
import importlib
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def environment_module():
    try:
        return importlib.import_module("retry_lab.environment")
    except ModuleNotFoundError as exc:
        if exc.name in {"retry_lab", "retry_lab.environment"}:
            pytest.fail("The local lab environment has not been implemented")
        raise


class LocalEngine:
    """A Docker CLI boundary double. Its resources persist across invocations."""

    owner_label = "systems.nxus.retry-lab.owner"
    reference = "example.test/pinned@sha256:" + "1" * 64

    def __init__(self, socket_path):
        self.host = f"unix://{socket_path}"
        self.calls = []
        self.resources = {kind: {} for kind in ("container", "network", "volume")}
        self.timeout_during = None
        self.compose_config_is_private = False
        self.binding = "127.0.0.1"

    @property
    def mutations(self):
        return [
            call for call in self.calls
            if "up" in call[0] or "rm" in call[0]
        ]

    def provision(self, project, token, *, comparison=False):
        labels = {
            "com.docker.compose.project": project,
            self.owner_label: token,
        }
        services = [("rabbitmq", 5672, 34001), ("postgres", 5432, 34002)]
        if comparison:
            services.append(("nats", 4222, 34003))
        for index, (service, port, host_port) in enumerate(services, start=1):
            name = f"{project}-{service}-1"
            container_id = str(index) * 64
            self.resources["container"][container_id] = {
                "Id": container_id,
                "Name": f"/{name}",
                "Config": {
                    "Labels": {
                        **labels,
                        "com.docker.compose.service": service,
                        "com.docker.compose.oneoff": "False",
                    },
                    "Image": self.reference,
                },
                "Image": "sha256:" + "3" * 64,
                "State": {"Running": True, "Health": {"Status": "healthy"}},
                "NetworkSettings": {
                    "Ports": {f"{port}/tcp": [{"HostIp": self.binding, "HostPort": str(host_port)}]},
                    "Networks": {f"{project}_lab": {"NetworkID": "4" * 64}},
                },
                "Mounts": [{"Type": "volume", "Name": f"{project}_{service}-data"}],
            }
            volume = f"{project}_{service}-data"
            self.resources["volume"][volume] = {
                "Name": volume, "Labels": {**labels, "com.docker.compose.volume": f"{service}-data"},
                "Driver": "local", "Scope": "local", "Options": None,
            }
        self.resources["network"]["4" * 64] = {
            "Id": "4" * 64,
            "Name": f"{project}_lab",
            "Labels": {**labels, "com.docker.compose.network": "lab"},
            "Containers": {str(index) * 64: {} for index in range(1, len(services) + 1)},
        }

    def run(self, args, *, env, timeout, **kwargs):
        args = list(args)
        self.calls.append((args, env, timeout))
        command = args[1:]
        if command[:2] == ["--host", self.host]:
            command = command[2:]
        if command == ["context", "show"]:
            result = "desktop-local\n"
        elif command[:2] == ["context", "inspect"]:
            result = json.dumps([{"Name": "desktop-local", "Endpoints": {"docker": {"Host": self.host}}}])
        elif command[0] == "compose":
            if self.timeout_during == "up":
                raise subprocess.TimeoutExpired(args, timeout)
            assert "up" in command
            client_config = Path(env.get("DOCKER_CONFIG", "."))
            self.compose_config_is_private = (
                client_config.is_absolute()
                and client_config.is_dir()
                and stat.S_IMODE(client_config.stat().st_mode) == 0o700
                and not (client_config / "config.json").exists()
            )
            filename = Path(command[command.index("--env-file") + 1])
            credentials = dict(line.split("=", 1) for line in filename.read_text().splitlines())
            project = command[command.index("--project-name") + 1]
            profile = command[command.index("--profile") + 1]
            self.provision(project, credentials["RETRY_LAB_OWNER_TOKEN"], comparison=profile == "broker-comparison")
            result = ""
        elif command[:2] == ["image", "inspect"]:
            result = json.dumps([{
                "Id": "sha256:" + "3" * 64, "Os": "linux", "Architecture": "arm64",
                "RepoDigests": [self.reference],
            }])
        else:
            kind, action, *rest = command
            if action == "rm" and self.timeout_during == "rm":
                raise subprocess.TimeoutExpired(args, timeout)
            resources = self.resources[kind]
            if action == "ls":
                resource_filter = rest[rest.index("--filter") + 1]
                result = "\n".join(
                    resource_id for resource_id, resource in resources.items()
                    if self.matches(kind, resource, resource_filter)
                )
            elif action == "inspect":
                result = json.dumps([resources[resource_id] for resource_id in rest])
            elif action == "rm":
                for resource_id in rest:
                    if not resource_id.startswith("--"):
                        del resources[resource_id]
                result = ""
            else:
                pytest.fail(f"Unexpected Docker action: {kind} {action}")
        return subprocess.CompletedProcess(args, 0, result, "")

    @staticmethod
    def matches(kind, resource, resource_filter):
        label_key = "Config" if kind == "container" else None
        labels = resource[label_key]["Labels"] if label_key else resource["Labels"]
        key, value = resource_filter.split("=", 1)
        if key == "label":
            label, expected = value.split("=", 1)
            return labels.get(label) == expected
        if key == "volume":
            return any(mount.get("Name") == value for mount in resource.get("Mounts", []))
        assert key == "name"
        return bool(re.search(value, resource["Name"]))


@pytest.fixture
def lab(tmp_path, monkeypatch, environment_module):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "compose.yaml").touch()
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="retry-env-") as sockdir:
        with socket.socket(socket.AF_UNIX) as local_socket:
            socket_path = Path(sockdir).resolve() / "docker.sock"
            local_socket.bind(os.fspath(socket_path))
            engine = LocalEngine(socket_path)
            monkeypatch.setattr(environment_module.subprocess, "run", engine.run)
            monkeypatch.setattr(environment_module.shutil, "which", lambda _: "/test/bin/docker")
            probes = []
            monkeypatch.setattr(
                environment_module, "_probe_connections",
                lambda endpoints, timeout: probes.append((endpoints, timeout)),
            )
            yield checkout, engine, probes


@pytest.mark.parametrize("endpoint", ["tcp://127.0.0.1:2375", "ssh://arbitrary.example"])
def test_external_docker_endpoint_is_refused_without_mutations(
    lab, environment_module, monkeypatch, endpoint
):
    checkout, engine, _ = lab
    monkeypatch.setenv("DOCKER_HOST", endpoint)
    with pytest.raises(environment_module.EnvironmentError, match="local Unix socket"):
        environment_module.LabEnvironment(checkout).start("demo")
    assert not engine.calls
    assert not (checkout / ".env.retry-lab").exists()


def test_mismatched_context_is_refused_before_compose(lab, environment_module, monkeypatch):
    checkout, engine, _ = lab
    monkeypatch.setenv("DOCKER_CONTEXT", "another-context")
    with pytest.raises(environment_module.EnvironmentError, match="context"):
        environment_module.LabEnvironment(checkout).start("demo")
    assert not engine.mutations


def test_fresh_start_rejects_collision_using_an_expected_resource_name(lab, environment_module):
    checkout, engine, _ = lab
    engine.provision("demo", "unrelated")
    engine.resources["container"]["1" * 64]["Config"]["Labels"] = {
        "com.docker.compose.project": "different-project"
    }
    with pytest.raises(environment_module.EnvironmentError, match="fresh"):
        environment_module.LabEnvironment(checkout).start("demo")
    assert not engine.mutations
    assert not (checkout / ".env.retry-lab").exists()


def test_start_pins_compose_to_private_credentials_and_probes_the_loopback_services(
    lab, environment_module, monkeypatch
):
    checkout, engine, probes = lab
    operator_config = checkout.parent / "operator-docker"
    operator_config.mkdir()
    (operator_config / "config.json").write_text("{}")
    monkeypatch.setenv("DOCKER_CONFIG", str(operator_config))
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "external")
    monkeypatch.setenv("COMPOSE_FILE", "/arbitrary.yml")
    monkeypatch.setenv("POSTGRES_PASSWORD", "operator-value")
    monkeypatch.setenv("RETRY_LAB_OWNER_TOKEN", "operator-value")
    manager = environment_module.LabEnvironment(checkout)
    endpoints = manager.start("demo")
    [up_call] = engine.mutations
    args, docker_env, timeout = up_call
    assert engine.compose_config_is_private
    assert docker_env.get("DOCKER_CONFIG") != str(operator_config)
    assert args[1:3] == ["--host", engine.host]
    expected_options = {
        "--project-name": "demo",
        "--profile": "lab",
        "--file": str(checkout / "compose.yaml"),
        "--project-directory": str(checkout),
    }
    for flag, value in expected_options.items():
        assert args[args.index(flag) + 1] == value
    for key in ("COMPOSE_PROJECT_NAME", "COMPOSE_FILE", "POSTGRES_PASSWORD", "RETRY_LAB_OWNER_TOKEN"):
        assert key not in docker_env
    env_file = Path(args[args.index("--env-file") + 1])
    assert env_file.parent.is_relative_to(checkout / ".env.retry-lab")
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert stat.S_IMODE((checkout / ".env.retry-lab").stat().st_mode) == 0o700
    assert "operator-value" not in env_file.read_text()
    assert (endpoints.amqp_port, endpoints.db_port) == (34001, 34002)
    assert {data["platform"] for data in endpoints.images.values()} == {"linux/arm64"}
    public_summary = endpoints.public_summary()
    assert "RabbitMQ 127.0.0.1:34001" in public_summary
    assert "PostgreSQL 127.0.0.1:34002" in public_summary
    assert all(value not in public_summary for value in (endpoints.amqp_url, endpoints.db_dsn))
    assert "amqp_url" not in repr(endpoints)
    assert "db_dsn" not in repr(endpoints)
    assert probes[0][0] == endpoints
    assert 0 < probes[0][1] <= timeout <= 60
    assert manager.get("demo") == endpoints
    with pytest.raises(environment_module.EnvironmentError, match="fresh"):
        manager.start("demo")
    assert engine.mutations == [up_call]


def test_start_refuses_a_service_bound_outside_loopback(lab, environment_module):
    checkout, engine, probes = lab
    engine.binding = "0.0.0.0"
    with pytest.raises(environment_module.EnvironmentError, match="loopback"):
        environment_module.LabEnvironment(checkout).start("demo")
    assert not probes


def test_reset_requires_exact_confirmation_before_docker(lab, environment_module):
    checkout, engine, _ = lab
    with pytest.raises(environment_module.EnvironmentError, match="confirm"):
        environment_module.LabEnvironment(checkout).reset("demo", "demo-other")
    assert not engine.calls


def test_reset_refuses_same_name_replacement_before_deletion(lab, environment_module):
    checkout, engine, _ = lab
    manager = environment_module.LabEnvironment(checkout)
    manager.start("demo")
    engine.resources["volume"]["demo_postgres-data"]["Labels"][engine.owner_label] = "other-owner"
    with pytest.raises(environment_module.EnvironmentError, match="ownership"):
        manager.reset("demo", "demo", on_scope=lambda _: pytest.fail("Scope is not owned"))
    assert len(engine.mutations) == 1


def test_reset_announces_verified_scope_before_exact_cleanup_and_preserves_evidence(
    lab, environment_module
):
    checkout, engine, _ = lab
    manager = environment_module.LabEnvironment(checkout)
    manager.start("demo")
    evidence_dir = checkout.parent / "retained"
    evidence_dir.mkdir()
    capture = evidence_dir / "comparison.json"
    capture.write_text('{"evidence":"retained"}')
    peer_id = "8" * 64
    peer = {"Name": "/demo-other-postgres-1", "Config": {"Labels": {}}, "Mounts": []}
    engine.resources["container"][peer_id] = peer
    announced = []

    def announce(scope):
        assert len(engine.mutations) == 1
        announced.append(scope)

    scope = manager.reset("demo", "demo", on_scope=announce)
    assert announced == [scope]
    assert set(scope.containers) == {"demo-rabbitmq-1", "demo-postgres-1"}
    assert scope.networks == ("demo_lab",)
    assert set(scope.volumes) == {"demo_rabbitmq-data", "demo_postgres-data"}
    assert engine.resources == {"container": {peer_id: peer}, "network": {}, "volume": {}}
    assert json.loads(capture.read_text()) == {"evidence": "retained"}


def test_start_and_reset_timeouts_are_bounded_and_the_same_project_remains_recoverable(
    lab, environment_module
):
    checkout, engine, _ = lab
    manager = environment_module.LabEnvironment(checkout, startup_timeout=2, teardown_timeout=1)
    engine.timeout_during = "up"
    with pytest.raises(environment_module.EnvironmentTimeout, match="readiness"):
        manager.start("demo")
    assert 0 < engine.mutations[0][2] <= 2
    engine.timeout_during = None
    manager.reset("demo", "demo")
    manager.start("demo")
    engine.timeout_during = "rm"
    with pytest.raises(environment_module.EnvironmentTimeout, match="teardown"):
        manager.reset("demo", "demo")
    assert 0 < engine.mutations[-1][2] <= 1
    engine.timeout_during = None
    manager.reset("demo", "demo")
    assert engine.resources == {"container": {}, "network": {}, "volume": {}}


def test_start_locks_same_local_project_across_checkouts(lab, environment_module, monkeypatch):
    checkout, engine, _ = lab
    peer_checkout = checkout.parent / "peer"
    peer_checkout.mkdir()
    (peer_checkout / "compose.yaml").touch()
    peer = environment_module.LabEnvironment(peer_checkout)
    contended = False

    def compete_before_creating_resources(args, **kwargs):
        nonlocal contended
        if "up" in args and not contended:
            contended = True
            with pytest.raises(environment_module.EnvironmentError, match="operation in progress"):
                peer.start("demo")
        return engine.run(args, **kwargs)

    monkeypatch.setattr(environment_module.subprocess, "run", compete_before_creating_resources)
    manager = environment_module.LabEnvironment(checkout)
    assert manager.start("demo").project == "demo"
    assert contended
    assert len(engine.mutations) == 1
    assert "--no-recreate" in engine.mutations[0][0]
    assert not (peer_checkout / ".env.retry-lab").exists()


def test_reset_refuses_an_owned_container_on_a_foreign_network(lab, environment_module):
    checkout, engine, _ = lab
    manager = environment_module.LabEnvironment(checkout)
    manager.start("demo")
    networks = engine.resources["container"]["1" * 64]["NetworkSettings"]["Networks"]
    networks["foreign_network"] = {"NetworkID": "8" * 64}
    with pytest.raises(environment_module.EnvironmentError, match="network ownership"):
        manager.reset("demo", "demo", on_scope=lambda _: pytest.fail("Scope is not owned"))
    assert len(engine.mutations) == 1


def test_reset_allows_an_unstarted_container_with_an_owned_network_pending(lab, environment_module):
    checkout, engine, _ = lab
    manager = environment_module.LabEnvironment(checkout)
    manager.start("demo")
    container = engine.resources["container"]["1" * 64]
    container["State"] = {"Running": False, "Status": "created"}
    container["NetworkSettings"]["Networks"]["demo_lab"]["NetworkID"] = ""
    scope = manager.reset("demo", "demo")
    assert "demo-rabbitmq-1" in scope.containers
    assert engine.resources == {"container": {}, "network": {}, "volume": {}}

@pytest.mark.parametrize("network_id", ("", "8" * 64))
def test_reset_refuses_running_container_without_owned_attachment(lab, environment_module, network_id):
    checkout, engine, _ = lab
    manager = environment_module.LabEnvironment(checkout)
    manager.start("demo")
    container = engine.resources["container"]["1" * 64]
    container["State"] = {"Running": True, "Status": "running"}
    container["NetworkSettings"]["Networks"]["demo_lab"]["NetworkID"] = network_id
    with pytest.raises(environment_module.EnvironmentError, match="network ownership"):
        manager.reset("demo", "demo", on_scope=lambda _: pytest.fail("Unsafe scope was announced"))
    assert len(engine.mutations) == 1


def _private_record(checkout, project):
    path = checkout / ".env.retry-lab" / f"{project}.env"
    return path, dict(line.split("=", 1) for line in path.read_text().splitlines())


def test_start_broker_comparison_adds_only_the_owned_loopback_nats_service(lab, environment_module):
    checkout, engine, probes = lab
    manager = environment_module.LabEnvironment(checkout)
    endpoints = manager.start("demo", profile="broker-comparison")
    path, private = _private_record(checkout, "demo")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert private["RETRY_LAB_STATE_VERSION"] == "1"
    assert private["RETRY_LAB_PROFILE"] == "broker-comparison"
    assert private["RETRY_LAB_NATS_USER"].startswith("lab_")
    assert private["RETRY_LAB_NATS_PASSWORD"] != private["RABBITMQ_DEFAULT_PASS"]
    assert endpoints.profile == "broker-comparison"
    assert endpoints.nats_port == 34003
    assert endpoints.nats_url == (
        f"nats://{private['RETRY_LAB_NATS_USER']}:{private['RETRY_LAB_NATS_PASSWORD']}@127.0.0.1:34003"
    )
    assert {"rabbitmq", "postgres", "nats"} == set(endpoints.images)
    assert set(engine.resources["volume"]) == {"demo_postgres-data", "demo_rabbitmq-data", "demo_nats-data"}
    assert len(probes) == 1 and probes[0][0] == endpoints
    assert "JetStream 127.0.0.1:34003" in endpoints.public_summary()
    assert "broker-comparison" in endpoints.public_summary()
    for value in (endpoints.nats_url, private["RETRY_LAB_NATS_USER"], private["RETRY_LAB_NATS_PASSWORD"]):
        assert value not in repr(endpoints) and value not in endpoints.public_summary()
    scope = manager.reset("demo", "demo")
    assert scope.containers == ("demo-nats-1", "demo-postgres-1", "demo-rabbitmq-1")
    assert scope.volumes == ("demo_nats-data", "demo_postgres-data", "demo_rabbitmq-data")
    assert not path.exists()


def test_default_and_legacy_records_remain_two_service_only(lab, environment_module):
    checkout, _, probes = lab
    manager = environment_module.LabEnvironment(checkout)
    endpoints = manager.start("demo")
    path, private = _private_record(checkout, "demo")
    assert private.pop("RETRY_LAB_STATE_VERSION") == "1"
    assert private.pop("RETRY_LAB_PROFILE") == "lab"
    assert not any("NATS" in key for key in private)
    path.write_text("".join(f"{key}={value}\n" for key, value in private.items()))
    legacy = manager.get("demo")
    assert legacy == endpoints and legacy.nats_url is None
    assert set(legacy.images) == {"postgres", "rabbitmq"}
    with pytest.raises(environment_module.EnvironmentError, match="comparison profile"):
        with manager.comparison("demo"):
            pytest.fail("legacy project was made available for comparison")
    assert len(probes) == 2
    scope = manager.reset("demo", "demo")
    assert len(scope.containers) == len(scope.volumes) == 2


def test_comparison_retains_its_lock_and_rechecks_owned_resources(lab, environment_module):
    checkout, engine, probes = lab
    manager = environment_module.LabEnvironment(checkout)
    manager.start("demo", profile="broker-comparison")
    with manager.comparison("demo") as session:
        assert len(probes) == 1  # Verify ownership before yielding; readiness runs after output can be claimed.
        with pytest.raises(environment_module.EnvironmentError, match="operation in progress"):
            manager.reset("demo", "demo")
        with pytest.raises(environment_module.EnvironmentError, match="operation in progress"):
            with manager.comparison("demo"):
                pytest.fail("a second comparison acquired the same project")
        assert len(engine.mutations) == 1
        assert session.ready().nats_port == 34003
        changed = engine.resources["volume"]["demo_nats-data"]["Labels"]
        original = changed[engine.owner_label]
        changed[engine.owner_label] = "another-owner"
        with pytest.raises(environment_module.EnvironmentError, match="ownership"):
            session.ready()
        changed[engine.owner_label] = original
        assert session.ready().nats_port == 34003
    with pytest.raises(environment_module.EnvironmentError, match="active"):
        session.ready()
    manager.reset("demo", "demo")


def test_comparison_refuses_foreign_nats_and_monitoring_bind_before_yield(lab, environment_module):
    checkout, engine, probes = lab
    manager = environment_module.LabEnvironment(checkout)
    manager.start("demo", profile="broker-comparison")
    container = engine.resources["container"]["3" * 64]
    labels = container["Config"]["Labels"]
    owner = labels[engine.owner_label]
    labels[engine.owner_label] = "unrelated"
    with pytest.raises(environment_module.EnvironmentError, match="ownership"):
        with manager.comparison("demo"):
            pytest.fail("foreign service passed ownership verification")
    labels[engine.owner_label] = owner
    container["NetworkSettings"]["Ports"]["8222/tcp"] = [{"HostIp": "127.0.0.1", "HostPort": "34004"}]
    with pytest.raises(environment_module.EnvironmentError, match="loopback"):
        with manager.comparison("demo"):
            pytest.fail("published monitoring passed ownership verification")
    assert len(engine.mutations) == len(probes) == 1


@pytest.mark.parametrize("account_unavailable", [False, True])
def test_jetstream_readiness_uses_private_url_and_account_info(environment_module, monkeypatch, account_unavailable):
    private_url = "nats://synthetic-user:synthetic-value@127.0.0.1:34003"
    calls = []

    class NatsError(Exception):
        pass

    class Client:
        def jetstream(self, *, timeout):
            assert 0 < timeout <= 2
            return self

        async def account_info(self):
            calls.append("account_info")
            if account_unavailable:
                raise NatsError(private_url)
            return object()

        async def close(self):
            calls.append("close")

    async def connect(url, **options):
        assert url == private_url
        assert options["allow_reconnect"] is False
        assert 0 < options["connect_timeout"] <= 2
        calls.append("connect")
        return Client()

    monkeypatch.setitem(sys.modules, "nats", SimpleNamespace(connect=connect))
    monkeypatch.setitem(sys.modules, "nats.errors", SimpleNamespace(Error=NatsError))
    if account_unavailable:
        with pytest.raises(OSError, match="authenticated readiness") as failure:
            asyncio.run(environment_module._probe_jetstream(private_url, 2))
        assert private_url not in str(failure.value)
    else:
        asyncio.run(environment_module._probe_jetstream(private_url, 2))
    assert calls == ["connect", "account_info", "close"]


def test_legacy_get_can_use_owned_comparison_project_without_jetstream_readiness(lab, environment_module):
    checkout, engine, probes = lab
    manager = environment_module.LabEnvironment(checkout, startup_timeout=1)
    manager.start("demo", profile="broker-comparison")
    manager.startup_timeout = 0.05
    container = engine.resources["container"]["3" * 64]
    container["State"]["Health"]["Status"] = "unhealthy"

    legacy = manager.get("demo")
    assert legacy.amqp_port == 34001 and legacy.db_port == 34002
    assert set(legacy.images) == {"rabbitmq", "postgres", "nats"}
    assert probes[-1][0].nats_url is None
    with manager.comparison("demo") as session:
        with pytest.raises(environment_module.EnvironmentTimeout, match="readiness"):
            session.ready()
        container["State"]["Health"]["Status"] = "healthy"
        assert session.ready().nats_url == probes[0][0].nats_url
    manager.reset("demo", "demo")

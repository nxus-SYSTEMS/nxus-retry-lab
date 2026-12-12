"""Supervise an actual worker at the commit/acknowledgment boundary."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
import json
import multiprocessing
import signal
from pathlib import Path
from time import monotonic
from uuid import uuid4

from . import report as proof
from . import trace
from .comparison_evidence import (
    BROKERS, FIXTURE_SOURCE_UNVERIFIED, MODES, SCHEDULING_FIXTURE_SOURCE_UNVERIFIED, SOURCE_CHANGED,
    write_broker_comparison,
)
from .contracts import (
    ContractError, Envelope, ProtectionMode, PublishStatus, RunReport, RunSpec, RunStatus,
    matches_inventory_seed, matches_scheduling_seed,
)
from .environment import EnvironmentError, EnvironmentTimeout, LabEndpoints, LabEnvironment
from .store import Store
from .trace import (
    Trace, committed_inventory_fixture_digest, create_output, dependency_identity, source_identity,
    validate_output, write_comparison, write_run,
)
from .transports.rabbitmq import RabbitTransport


_RUN_LIMIT = 120.0
_SQL_LIMIT = 5.0
_EXIT_LIMIT = 5.0
_CLEANUP_LIMIT = 5.0
_PUBLISH_LIMIT = 10.0
_WORKER_LIMIT = 15.0
_CHECKPOINT_LIMIT = 15.0
_REDELIVERY_LIMIT = 15.0
_COMPARISON_RUN_LIMIT = 150.0
_COMPARISON_REDELIVERY_LIMIT = 45.0
_REPLACEMENT_HANDLING_LIMIT = 15.0
_INSPECT_FIRST = "Inspect the retained evidence before retrying."
_POSTCOMMIT = "postcommit-preack"
_PRECOMMIT = "precommit"


class IncompleteRun(RuntimeError):
    """The supervisor could not establish the required causal sequence."""


class _DeadlineExpired(IncompleteRun):
    """The supervisor reached a required phase deadline."""


def _transport(broker: str, endpoint: str, destination: str):
    if broker == "jetstream":
        from .transports.jetstream import JetStreamTransport

        return JetStreamTransport(endpoint, destination)
    return RabbitTransport(endpoint, destination)


def _worker_events(ipc, amqp_url: str, dsn: str, queue: str, run_id: str, scenario: str,
                   mode: str, worker_id: str, fault: str | None, deliveries: int,
                   broker: str, comparison: bool) -> None:
    def send(kind: str, **row) -> None:
        ipc.send((kind, {"worker_id": worker_id, **row}))

    async def execute() -> None:
        async with _transport(broker, amqp_url, queue) as transport:
            await transport.start_consumer()
            send("worker_ready")
            for _ in range(deliveries):
                delivery = await transport.receive()
                envelope = Envelope.from_bytes(delivery.body, run_id, expected_scenario=scenario)
                sent = {"event_id": envelope.event_id, "operation_id": envelope.operation_id}
                facts = {"body_sha256": sha256(delivery.body).hexdigest()}
                if broker == "rabbitmq":
                    facts.update(redelivered=delivery.metadata.redelivered,
                                 channel_tag=delivery.metadata.delivery_tag)
                if comparison:
                    facts["native"] = delivery.metadata.native or {
                        "channel_tag": facts["channel_tag"], "redelivered": facts["redelivered"],
                    }
                send("delivery_received", **sent, **facts)
                if fault == "race":
                    send("race_ready", **sent)
                    if ipc.recv() != "release":
                        return

                def precommit() -> None:
                    send("checkpoint_observed", **sent, name=_PRECOMMIT, preceding="writes_staged")
                    ipc.recv()
                    raise IncompleteRun("Precommit worker must stop at the staged-write checkpoint.")

                outcome = Store(dsn).apply_delivery(
                    envelope, ProtectionMode(mode), before_commit=precommit if fault == _PRECOMMIT else None,
                )
                terminal = outcome.disposition.value == "terminal_reject"
                boundary = "conflict_diagnostic" if terminal else "outer_transaction"
                send("commit_observed", **sent, boundary=boundary)
                send("delivery_result", **sent, result=dict(outcome.result),
                     disposition=outcome.disposition.value)
                if fault == _POSTCOMMIT:
                    send("checkpoint_observed", **sent, name=fault, preceding="outer_commit")
                    ipc.recv()
                    return
                if terminal:
                    await transport.reject(delivery)
                    send("terminal_reject_attempted", **sent)
                elif comparison:
                    def attempting() -> None:
                        send("ack_attempted", **sent)

                    receipt = await transport.ack(delivery, on_attempt=attempting)
                    send("ack_receipt", **sent, broker_receipt=receipt or "unknown")
                else:
                    await transport.ack(delivery)
                    send("ack_attempted", **sent, broker_receipt="unknown")

    try:
        asyncio.run(execute())
    except Exception as error:
        try:
            send("worker_error", error_type=type(error).__name__)
        except (OSError, ValueError):
            pass
    finally:
        ipc.close()


class Worker:
    """A single owned process and a private observation pipe."""

    _comparison = False

    def __init__(self, lab: LabEndpoints, spec: RunSpec, queue: str, worker_id: str,
                 *, fault: str | None = None, deliveries: int = 1,
                 broker_comparison: bool = False) -> None:
        context = multiprocessing.get_context("spawn")
        self._reader, sender = context.Pipe()
        self.worker_id = worker_id
        self._comparison = broker_comparison
        endpoint = lab.nats_url if spec.transport == "jetstream" else lab.amqp_url
        self._process = context.Process(
            target=_worker_events,
            args=(sender, endpoint, lab.db_dsn, queue, spec.run_id, spec.scenario,
                  spec.mode.value, worker_id, fault, deliveries, spec.transport, broker_comparison),
            daemon=True,
        )
        self.closed = False
        try:
            self._process.start()
        finally:
            sender.close()

    def expect(
        self, trace: Trace, kind: str, wait: float, *, record: bool = True, required: bool = True,
    ) -> dict | None:
        if not self._reader.poll(wait):
            if not required:
                return None
            raise _DeadlineExpired(f"Timed out awaiting {kind}. {_INSPECT_FIRST}")
        try:
            observed, details = self._reader.recv()
        except EOFError as error:
            if not required:
                return None
            raise IncompleteRun(f"Worker exited before {kind}.") from error
        if record:
            trace.append(observed, details)
        if observed != kind:
            description = details.get("error_type", observed)
            raise IncompleteRun(f"Expected {kind}, observed {description}.")
        return details

    def release(self) -> None:
        self._reader.send("release")

    def finish(self, trace: Trace, *, force: bool, wait: float) -> bool:
        if self.closed:
            return False
        requested = force and self._process.is_alive()
        if requested:
            self._process.kill()
        self._process.join(wait)
        if self._process.exitcode is None:
            raise _DeadlineExpired(f"Worker exit could not be confirmed before the deadline. {_INSPECT_FIRST}")
        code = self._process.exitcode
        forced = requested and code == -signal.SIGKILL
        unexpected = False
        if self._comparison:
            while self._reader.poll(0):
                try:
                    kind, details = self._reader.recv()
                except EOFError:
                    break
                if not force and kind == "ack_receipt":
                    # A receipt after the handling budget cannot extend the trial.
                    continue
                trace.append(kind, details)
                unexpected = True
        trace.append("worker_exited", {"worker_id": self.worker_id,
                                      "exit_code": code, "forced": forced})
        self._reader.close()
        self._process.close()
        self.closed = True
        if unexpected:
            raise IncompleteRun("The worker emitted unexpected observations before exit.")
        if not force and code != 0:
            raise IncompleteRun(f"Replacement worker exited abnormally. {_INSPECT_FIRST}")
        return forced


def _load_fixture(
    root: Path, spec: RunSpec, *, broker_comparison: bool = False,
) -> tuple[bytes, dict, Envelope]:
    spec.validate_scope(broker_comparison=broker_comparison)
    fixture = spec.fixture or (root / "scenarios" / f"{spec.scenario}.json")
    try:
        data = fixture.read_bytes()
        parsed = json.loads(data)
        [request] = parsed["requests"]
        if parsed["scenario"] != spec.scenario:
            raise ValueError("scenario mismatch")
        seed = parsed["seed"]
        if broker_comparison and spec.scenario == "scheduling" and seed != {}:
            raise ValueError("the scheduling comparison starts with an empty seed")
        envelope = Envelope(run_id=spec.run_id, scenario=spec.scenario, **request)
        envelope.operation_semantics()
    except (OSError, ValueError, KeyError, TypeError):
        raise ContractError("scenario fixture is missing or invalid") from None
    return data, seed, envelope


async def _publish(lab: LabEndpoints, queue: str, envelope: Envelope,
                   attempt: str, wait: float, *, broker: str = "rabbitmq", on_attempt=None):
    endpoint = lab.nats_url if broker == "jetstream" else lab.amqp_url
    async with asyncio.timeout(wait):
        async with _transport(broker, endpoint, queue) as transport:
            if broker == "jetstream":
                await transport.prepare()
            if on_attempt is not None:
                on_attempt()
            return await transport.publish(envelope, attempt_id=attempt, timeout=wait)


def _is_redelivery(spec: RunSpec, observed: dict) -> bool:
    if spec.transport == "jetstream":
        return observed["native"]["delivery_count"] > 1
    return observed["redelivered"]


def _verify_native_delivery(spec: RunSpec, accepted: dict, delivered: dict, count: int) -> None:
    if spec.transport == "rabbitmq":
        return
    destination = spec.broker_destination
    publication = accepted["native"]
    delivery = delivered["native"]
    if (
        delivery.get("stream") != destination["stream"]
        or delivery.get("consumer") != destination["consumer"]
        or delivery.get("stream_sequence") != publication.get("stream_sequence")
        or delivery.get("delivery_count") != count
    ):
        raise IncompleteRun("JetStream delivery does not match the confirmed stream and durable consumer.")


def _observe_run(
    spec: RunSpec, root: Path, lab: LabEndpoints, *,
    omit_checkpoint: bool = False, prepared: tuple[bytes, dict, Envelope] | None = None,
    broker_comparison: bool = False, comparison_source: dict | None = None,
) -> RunReport:
    run_duration = _COMPARISON_RUN_LIMIT if broker_comparison else _RUN_LIMIT
    redelivery_duration = _COMPARISON_REDELIVERY_LIMIT if broker_comparison else _REDELIVERY_LIMIT
    limit = monotonic() + run_duration
    raw, seed, envelope = (
        prepared if prepared is not None else _load_fixture(root, spec, broker_comparison=broker_comparison)
    )
    expected_payload = dict(envelope.operation_semantics()["payload"])
    trace = Trace(spec, version=2) if broker_comparison else Trace(spec)
    worker_set = []
    readbacks = []
    phase = "initialize"

    def phase_deadline(name: str, cap: float) -> float:
        nonlocal phase
        phase = name
        return min(limit, monotonic() + cap)

    def remaining(deadline: float) -> float:
        wait = deadline - monotonic()
        if wait <= 0:
            raise _DeadlineExpired(f"Deadline expired during {phase}. {_INSPECT_FIRST}")
        return wait

    def expect(worker: Worker, event: str, cap: float, *, record: bool = True) -> dict:
        return worker.expect(trace, event, remaining(phase_deadline(event, cap)), record=record)

    dependencies = (
        dependency_identity(root, broker=spec.transport) if broker_comparison and spec.transport == "jetstream"
        else dependency_identity(root)
    )
    images = lab.images
    if not broker_comparison:
        images = {key: value for key, value in images.items() if key in ("rabbitmq", "postgres")}
    started = {
        "source": comparison_source if comparison_source is not None else source_identity(root),
        "dependencies": dependencies,
        "images": images, "fixture_sha256": sha256(raw).hexdigest(),
        "namespace": spec.run_id, "fault": spec.fault,
        "invocation": {
            "command": "retry-lab compare" if spec.comparison_id else "retry-lab run",
            "arguments": {"project": spec.project, "scenario": spec.scenario,
                          "mode": spec.mode.value, "output": "<fresh-output>"},
        },
        "deadlines_seconds": {"initialize": _SQL_LIMIT, "sql": _SQL_LIMIT, "publish": _PUBLISH_LIMIT,
                              "worker_ready": _WORKER_LIMIT, "checkpoint": _CHECKPOINT_LIMIT,
                              "redelivery": redelivery_duration, "worker_exit": _EXIT_LIMIT,
                              "run": run_duration, "cleanup": _CLEANUP_LIMIT},
    }
    if broker_comparison:
        started.update(
            destination=spec.broker_destination,
            seed=seed,
            request={
                "event_id": envelope.event_id, "operation_id": envelope.operation_id,
                "operation_type": envelope.operation_type,
                # The wire digest binds the exact request. Semantic comparison uses the normalized slot.
                "payload": dict(envelope.payload) if spec.scenario == "scheduling" else expected_payload,
            },
            invocation={"command": "retry-lab compare-brokers", "arguments": {
                "project": spec.project, "output": "<fresh-output>",
            }},
        )
        if spec.scenario == "scheduling":
            started["invocation"]["arguments"]["scenario"] = spec.scenario
        started["deadlines_seconds"]["replacement_handling"] = _REPLACEMENT_HANDLING_LIMIT
        if spec.transport == "jetstream":
            started["deadlines_seconds"]["ack_wait"] = 30.0
    trace.append("run_started", started)
    store = Store(lab.db_dsn)
    queue = spec.destination
    status, reason = RunStatus.INCOMPLETE, None
    deadline_exceeded = False

    def readback(name: str) -> dict:
        options = {"include_inventory_item": True} if broker_comparison and spec.scenario == "inventory" else {}
        state = store.readback(spec.run_id, spec.scenario, deadline=phase_deadline(name, _SQL_LIMIT), **options)
        observed = {"phase": name, "state": state, "provenance": "independent_postgresql"}
        if broker_comparison:
            observed["namespace"] = spec.run_id
        trace.append("readback_observed", observed)
        readbacks.append(len(trace.events))
        return state

    def start_worker(worker_id: str, fault: str | None = None) -> Worker:
        deadline = phase_deadline("worker_ready", _WORKER_LIMIT)
        remaining(deadline)
        options = {"broker_comparison": True} if broker_comparison else {}
        worker = Worker(lab, spec, queue, worker_id, fault=fault, **options)
        worker_set.append(worker)
        worker.expect(trace, "worker_ready", remaining(deadline))
        return worker

    def finish(worker: Worker, *, force: bool) -> bool:
        return worker.finish(trace, force=force, wait=remaining(phase_deadline("worker_exit", _EXIT_LIMIT)))

    try:
        store.initialize(spec.run_id, spec.scenario, seed, mode=spec.mode,
                         deadline=phase_deadline("initialize", _SQL_LIMIT))
        if broker_comparison:
            initial = readback("initial")
            if spec.scenario == "scheduling":
                if not matches_scheduling_seed(initial, seed):
                    raise IncompleteRun("The independently observed starting scheduling scope is not empty.")
            elif not matches_inventory_seed(initial, seed):
                raise IncompleteRun("The independently observed starting inventory does not match the fixture.")
        attempt = uuid4().hex
        published = {"attempt_id": attempt, "event_id": envelope.event_id,
                     "operation_id": envelope.operation_id,
                     "destination": spec.broker_destination if broker_comparison else queue}
        attempted = False

        def record_attempt() -> None:
            nonlocal attempted
            attempted = True
            trace.append("publish_attempted", published)

        if not broker_comparison:
            record_attempt()
        try:
            wait = remaining(phase_deadline("publish", _PUBLISH_LIMIT))
            options = {"broker": spec.transport, "on_attempt": record_attempt} if broker_comparison else {}
            result = asyncio.run(_publish(lab, queue, envelope, attempt, wait, **options))
        except Exception as error:
            if attempted:
                trace.append("publish_failed", {**published, "status": "unknown",
                                                "error_type": type(error).__name__})
                reason = "Publisher confirmation is unknown."
            else:
                reason = "Broker setup stopped before the publisher call."
            if isinstance(error, TimeoutError):
                raise _DeadlineExpired(f"{reason} {_INSPECT_FIRST}") from error
            raise IncompleteRun(f"{reason} {_INSPECT_FIRST}") from error
        if result.status != PublishStatus.CONFIRMED:
            trace.append("publish_failed", {**published, "status": result.status.value})
            raise IncompleteRun(f"A routed persistent publish was not confirmed. {_INSPECT_FIRST}")
        accepted = {**published, "status": result.status.value}
        if broker_comparison:
            accepted["native"] = result.native
        trace.append("publish_confirmed", accepted)

        first = start_worker("worker-1", spec.fault)
        delivery = expect(first, "delivery_received", _WORKER_LIMIT)
        if _is_redelivery(spec, delivery) or delivery["body_sha256"] != sha256(envelope.to_bytes()).hexdigest():
            raise IncompleteRun(f"First broker delivery does not match the confirmed publish. {_INSPECT_FIRST}")
        if broker_comparison:
            _verify_native_delivery(spec, accepted, delivery, 1)
        if spec.fault == _PRECOMMIT:
            checkpoint = expect(first, "checkpoint_observed", _CHECKPOINT_LIMIT)
            if checkpoint["name"] != _PRECOMMIT or checkpoint["preceding"] != "writes_staged":
                raise IncompleteRun(f"The precommit barrier did not witness staged writes. {_INSPECT_FIRST}")
            if not finish(first, force=True):
                raise IncompleteRun(f"The supervisor did not observe the intended forced worker exit. {_INSPECT_FIRST}")
            original = readback("after_exit_before_restart")
        else:
            deadline = phase_deadline("checkpoint_observed", _CHECKPOINT_LIMIT)
            first.expect(trace, "commit_observed", remaining(deadline))
            first.expect(trace, "delivery_result", remaining(deadline))
            if omit_checkpoint:
                # Drop the observation while the real worker stays parked.
                first.expect(trace, "checkpoint_observed", remaining(deadline), record=False)
                deadline = min(deadline, monotonic() + 0.25)
            checkpoint = first.expect(trace, "checkpoint_observed", remaining(deadline))
            if checkpoint["name"] != _POSTCOMMIT or checkpoint["preceding"] != "outer_commit":
                raise IncompleteRun(f"The postcommit barrier did not witness the outer commit. {_INSPECT_FIRST}")
            readback("at_checkpoint")
            if not finish(first, force=True):
                raise IncompleteRun(f"The supervisor did not observe the intended forced worker exit. {_INSPECT_FIRST}")

        replacement = start_worker("worker-2")
        deadline = phase_deadline("redelivery", redelivery_duration)
        replay = replacement.expect(trace, "delivery_received", remaining(deadline))
        if not _is_redelivery(spec, replay) or any(
            replay[key] != delivery[key] for key in ("event_id", "operation_id", "body_sha256")
        ):
            raise IncompleteRun(f"Replacement did not receive the matching broker redelivery. {_INSPECT_FIRST}")
        if broker_comparison:
            _verify_native_delivery(spec, accepted, replay, 2)
            deadline = phase_deadline("replacement_handling", _REPLACEMENT_HANDLING_LIMIT)
            replacement.expect(trace, "commit_observed", remaining(deadline))
            next_result = replacement.expect(trace, "delivery_result", remaining(deadline))
            replacement.expect(trace, "ack_attempted", remaining(deadline))
            replacement.expect(trace, "ack_receipt", max(0, deadline - monotonic()), required=False)
        else:
            expect(replacement, "commit_observed", _REDELIVERY_LIMIT)
            next_result = expect(replacement, "delivery_result", _REDELIVERY_LIMIT)
            expect(replacement, "ack_attempted", _REDELIVERY_LIMIT)
        final = readback("after_recovery")
        finish(replacement, force=False)

        phase = "verification"
        remaining(limit)
        if spec.fault == _PRECOMMIT:
            valid = (
                original["stock"] == 10
                and not any(original[key] for key in ("reservations", "receipts", "results"))
                and final["stock"] == 9
                and all(len(final[key]) == 1 for key in ("reservations", "receipts", "results"))
                and next_result["disposition"] == "applied"
                and next_result["result"] == final["results"][0]["result"]
            )
        elif broker_comparison:
            manifest = {
                "schema_version": 2, "comparison_id": spec.comparison_id, "run_id": spec.run_id,
                "scenario": spec.scenario, "broker": spec.transport, "mode": spec.mode.value,
                "destination": spec.broker_destination, "started": started, "status": "verified",
                "reason": None, "readback_refs": readbacks,
            }
            checked = proof.verify_broker_trial(manifest, trace.events, live=True)
            if checked["status"] == "incomplete":
                raise IncompleteRun(f"{checked['gaps'][0]} {_INSPECT_FIRST}")
            valid = checked["status"] == "verified"
        else:
            manifest = {"run_id": spec.run_id, "mode": spec.mode.value, "scenario": spec.scenario,
                        "status": "verified", "readback_refs": readbacks}
            try:
                _, valid, _ = proof.verify_complete_leg(manifest, trace.events, expected_payload, live=True)
            except ValueError as error:
                raise IncompleteRun(f"{error} {_INSPECT_FIRST}") from error
        remaining(limit)
        status = RunStatus.VERIFIED if valid else RunStatus.FAILED
        if status == RunStatus.FAILED:
            reason = "Independent committed results differ from the scenario fixture expectations."
    except IncompleteRun as error:
        reason = str(error)
        deadline_exceeded = isinstance(error, _DeadlineExpired)
    except TimeoutError:
        reason = f"Deadline expired during {phase}. {_INSPECT_FIRST}"
        deadline_exceeded = True
    except Exception as error:
        reason = f"Execution stopped during {phase} ({type(error).__name__}). {_INSPECT_FIRST}"
    finally:
        cleanup_deadline = monotonic() + _CLEANUP_LIMIT
        for worker in worker_set:
            if not worker.closed:
                try:
                    worker.finish(trace, force=True, wait=max(0.0, cleanup_deadline - monotonic()))
                except IncompleteRun:
                    status = RunStatus.INCOMPLETE
                    cleanup_reason = "Owned worker cleanup could not be confirmed. Check this exact project before retrying."
                    reason = f"{reason} {cleanup_reason}" if reason else cleanup_reason
    finish_details = {"status": status.value, "reason": reason}
    if status == RunStatus.INCOMPLETE:
        finish_details["phase"] = phase
        if broker_comparison and deadline_exceeded:
            finish_details["deadline_exceeded"] = True
    trace.append("run_finished", finish_details)
    return RunReport(spec, status, tuple(trace.events), tuple(readbacks), reason)


def run_scenario(spec: RunSpec, *, root: Path | None = None) -> RunReport:
    root = (root or Path.cwd()).resolve()
    prepared = _load_fixture(root, spec)
    return _observe_run(spec, root, LabEnvironment(root).get(spec.project), prepared=prepared)


def run_comparison(
    project: str, scenario: str, output: Path, *, root: Path | None = None,
    _omit_checkpoint: bool = False,
) -> dict:
    root = (root or Path.cwd()).resolve()
    comparison_id = uuid4().hex
    specs = [
        RunSpec(project, uuid4().hex, scenario, mode, comparison_id=comparison_id)
        for mode in ProtectionMode
    ]
    prepared = [_load_fixture(root, spec) for spec in specs]
    output = create_output(Path(output), root)
    try:
        lab = LabEnvironment(root).get(project)
    except EnvironmentTimeout as error:
        return write_comparison(output, scenario, comparison_id, [],
                                incomplete_phase="service_readiness", initial_reason=str(error))
    reports = []
    for spec, fixture in zip(specs, prepared):
        report = _observe_run(spec, root, lab, omit_checkpoint=_omit_checkpoint, prepared=fixture)
        reports.append(report)
        if report.status == RunStatus.INCOMPLETE:
            break
    return write_comparison(output, scenario, comparison_id, reports)


def run_broker_comparison(
    project: str, output: Path, *, scenario: str = "inventory", root: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict:
    return _run_broker_comparison(project, output, scenario=scenario, root=root, progress=progress)


def _capture_incomplete_scheduling(project: str, output: Path, *, root: Path) -> dict:
    """Acceptance-only capture of a real trial with the checkpoint observation withheld."""
    return _run_broker_comparison(project, output, scenario="scheduling", root=root, omit_checkpoint=True)


def _run_broker_comparison(
    project: str, output: Path, *, scenario: str, root: Path | None,
    progress: Callable[[str], None] | None = None, omit_checkpoint: bool = False,
) -> dict:
    root = (root or Path.cwd()).resolve()
    destination = validate_output(Path(output), root)
    comparison_id = uuid4().hex
    specs = [
        RunSpec(project, uuid4().hex, scenario, ProtectionMode(mode),
                transport=broker, comparison_id=comparison_id)
        for broker in BROKERS for mode in MODES
    ]
    source = source_identity(root)
    raw, seed, exemplar = _load_fixture(root, specs[0], broker_comparison=True)
    fixture_source = source_identity(root)
    source_after = fixture_source if fixture_source != source else None
    if scenario == "inventory" and (seed != {"item_id": exemplar.payload["item_id"], "stock": 10}
                                    or type(seed["stock"]) is not int or exemplar.payload["quantity"] != 1):
        raise ContractError("The comparison requires the ten-unit inventory seed and a one-unit request.")
    fixture_digest = sha256(raw).hexdigest()
    fixture_gap = None
    if source_after is None and source["working_tree"] == "clean":
        if scenario == "scheduling":
            committed = trace.committed_fixture_digest(root, source["revision"], scenario)
            if committed != fixture_digest:
                fixture_gap = SCHEDULING_FIXTURE_SOURCE_UNVERIFIED
        elif committed_inventory_fixture_digest(root, source["revision"]) != fixture_digest:
            fixture_gap = FIXTURE_SOURCE_UNVERIFIED

    reports = []
    unstarted = {}

    def check_source() -> str | None:
        nonlocal source_after
        if source_after is not None:
            return SOURCE_CHANGED
        observed = source_identity(root)
        if observed == source:
            return None
        if not reports:
            source_after = observed
        else:
            latest = reports[-1]
            finish = latest.observations[-1]
            details = finish["details"]
            if "source_after" not in details:
                details = {**details, "source_after": observed}
                if latest.status is not RunStatus.INCOMPLETE:
                    details.update(status="incomplete", phase="source_identity", reason=SOURCE_CHANGED)
                reports[-1] = replace(latest, status=RunStatus.INCOMPLETE, reason=details["reason"],
                                      observations=(*latest.observations[:-1], {**finish, "details": details}))
        return SOURCE_CHANGED

    with LabEnvironment(root).comparison(project) as session:
        output_root = create_output(destination, root)
        unavailable = check_source() or fixture_gap
        if unavailable is None:
            try:
                lab = session.ready()
            except EnvironmentTimeout as error:
                unavailable = str(error)
        for index, spec in enumerate(specs):
            key = spec.transport, spec.mode.value
            if omit_checkpoint and key != ("jetstream", "protected"):
                unstarted[key] = "The scheduling checkpoint-loss exercise runs only protected JetStream."
                continue
            if unavailable is None:
                unavailable = check_source()
            if unavailable is not None:
                unstarted[key] = unavailable
                continue
            if progress:
                progress(f"Trial {index + 1} of {len(specs)}. {spec.transport} {spec.mode.value}.")
            envelope = replace(exemplar, run_id=spec.run_id)
            observation_options = {"omit_checkpoint": True} if omit_checkpoint else {}
            result = _observe_run(
                spec, root, lab, prepared=(raw, seed, envelope),
                broker_comparison=True, comparison_source=source, **observation_options,
            )
            reports.append(result)
            unavailable = check_source()
            result = reports[-1]
            if progress:
                progress(f"{spec.transport} {spec.mode.value} trial {result.status.value}.")
            if unavailable is None and result.status is RunStatus.INCOMPLETE and index < len(specs) - 1:
                try:
                    lab = session.ready()
                except EnvironmentError as error:
                    unavailable = str(error)
        check_source()
        scenario_options = {"scenario": scenario} if scenario == "scheduling" else {}
        return write_broker_comparison(
            output_root, comparison_id, reports, fixture_sha256=fixture_digest,
            source=source, unstarted=unstarted, source_after=source_after,
            check_source=lambda: source_identity(root), **scenario_options,
        )


def run_to_output(spec: RunSpec, output: Path, *, root: Path | None = None) -> dict:
    root = (root or Path.cwd()).resolve()
    prepared = _load_fixture(root, spec)
    output = create_output(Path(output), root)
    try:
        lab = LabEnvironment(root).get(spec.project)
    except EnvironmentTimeout as error:
        trace = Trace(spec)
        trace.append("run_finished", {"status": "incomplete", "phase": "service_readiness", "reason": str(error)})
        return write_run(output, RunReport(spec, RunStatus.INCOMPLETE, tuple(trace.events), reason=str(error)))
    return write_run(output, _observe_run(spec, root, lab, prepared=prepared))

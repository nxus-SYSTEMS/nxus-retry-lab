"""Supervise an actual worker at the commit/acknowledgment boundary."""

from __future__ import annotations

import asyncio
from hashlib import sha256
import json
import multiprocessing
import signal
from pathlib import Path
from time import monotonic
from uuid import uuid4

from . import report as proof
from .contracts import ContractError, Envelope, ProtectionMode, PublishStatus, RunReport, RunSpec, RunStatus
from .environment import EnvironmentTimeout, LabEndpoints, LabEnvironment
from .store import Store
from .trace import Trace, create_output, dependency_identity, source_identity, write_comparison, write_run
from .transports.rabbitmq import RabbitTransport


_RUN_LIMIT = 120.0
_SQL_LIMIT = 5.0
_EXIT_LIMIT = 5.0
_CLEANUP_LIMIT = 5.0
_PUBLISH_LIMIT = 10.0
_WORKER_LIMIT = 15.0
_CHECKPOINT_LIMIT = 15.0
_REDELIVERY_LIMIT = 15.0
_INSPECT_FIRST = "Inspect the retained evidence before retrying."
_POSTCOMMIT = "postcommit-preack"
_PRECOMMIT = "precommit"


class IncompleteRun(RuntimeError):
    """The supervisor could not establish the required causal sequence."""


def _worker_events(ipc, amqp_url: str, dsn: str, queue: str, run_id: str, scenario: str,
                   mode: str, worker_id: str, fault: str | None, deliveries: int) -> None:
    def send(kind: str, **row) -> None:
        ipc.send((kind, {"worker_id": worker_id, **row}))

    async def execute() -> None:
        async with RabbitTransport(amqp_url, queue) as transport:
            await transport.start_consumer()
            send("worker_ready")
            for _ in range(deliveries):
                delivery = await transport.receive()
                envelope = Envelope.from_bytes(delivery.body, run_id, expected_scenario=scenario)
                sent = {"event_id": envelope.event_id, "operation_id": envelope.operation_id}
                send("delivery_received", **sent, redelivered=delivery.metadata.redelivered,
                     channel_tag=delivery.metadata.delivery_tag,
                     body_sha256=sha256(delivery.body).hexdigest())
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

    def __init__(self, lab: LabEndpoints, spec: RunSpec, queue: str, worker_id: str,
                 *, fault: str | None = None, deliveries: int = 1) -> None:
        context = multiprocessing.get_context("spawn")
        self._reader, sender = context.Pipe()
        self.worker_id = worker_id
        self._process = context.Process(
            target=_worker_events,
            args=(sender, lab.amqp_url, lab.db_dsn, queue, spec.run_id, spec.scenario,
                  spec.mode.value, worker_id, fault, deliveries),
            daemon=True,
        )
        self.closed = False
        try:
            self._process.start()
        finally:
            sender.close()

    def expect(self, trace: Trace, kind: str, wait: float, *, record: bool = True) -> dict:
        if not self._reader.poll(wait):
            raise IncompleteRun(f"Timed out awaiting {kind}. {_INSPECT_FIRST}")
        try:
            observed, details = self._reader.recv()
        except EOFError as error:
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
            raise IncompleteRun(f"Worker exit could not be confirmed before the deadline. {_INSPECT_FIRST}")
        code = self._process.exitcode
        forced = requested and code == -signal.SIGKILL
        trace.append("worker_exited", {"worker_id": self.worker_id,
                                      "exit_code": code, "forced": forced})
        self._reader.close()
        self._process.close()
        self.closed = True
        if not force and code != 0:
            raise IncompleteRun(f"Replacement worker exited abnormally. {_INSPECT_FIRST}")
        return forced


def _load_fixture(root: Path, spec: RunSpec) -> tuple[bytes, dict, Envelope]:
    faults = {_POSTCOMMIT}
    if spec.scenario == "inventory" and spec.mode == ProtectionMode.PROTECTED:
        faults.add(_PRECOMMIT)
    if spec.transport != "rabbitmq" or spec.scenario not in {"inventory", "scheduling"} or spec.fault not in faults:
        raise ContractError("unsupported scenario, fault or transport")
    fixture = spec.fixture or (root / "scenarios" / f"{spec.scenario}.json")
    try:
        data = fixture.read_bytes()
        parsed = json.loads(data)
        [request] = parsed["requests"]
        if parsed["scenario"] != spec.scenario:
            raise ValueError("scenario mismatch")
        seed = parsed["seed"]
        envelope = Envelope(run_id=spec.run_id, scenario=spec.scenario, **request)
        envelope.operation_semantics()
    except (OSError, ValueError, KeyError, TypeError):
        raise ContractError("scenario fixture is missing or invalid") from None
    return data, seed, envelope


async def _publish(lab: LabEndpoints, queue: str, envelope: Envelope,
                   attempt: str, wait: float):
    async with asyncio.timeout(wait):
        async with RabbitTransport(lab.amqp_url, queue) as broker:
            return await broker.publish(envelope, attempt_id=attempt, timeout=wait)


def _observe_run(
    spec: RunSpec, root: Path, lab: LabEndpoints, *,
    omit_checkpoint: bool = False, prepared: tuple[bytes, dict, Envelope] | None = None,
) -> RunReport:
    limit = monotonic() + _RUN_LIMIT
    raw, seed, envelope = prepared if prepared is not None else _load_fixture(root, spec)
    expected_payload = dict(envelope.operation_semantics()["payload"])
    trace = Trace(spec)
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
            raise IncompleteRun(f"Deadline expired during {phase}. {_INSPECT_FIRST}")
        return wait

    def expect(worker: Worker, event: str, cap: float, *, record: bool = True) -> dict:
        return worker.expect(trace, event, remaining(phase_deadline(event, cap)), record=record)

    trace.append("run_started", {
        "source": source_identity(root), "dependencies": dependency_identity(root),
        "images": lab.images, "fixture_sha256": sha256(raw).hexdigest(),
        "namespace": spec.run_id, "fault": spec.fault,
        "invocation": {
            "command": "retry-lab compare" if spec.comparison_id else "retry-lab run",
            "arguments": {"project": spec.project, "scenario": spec.scenario,
                          "mode": spec.mode.value, "output": "<fresh-output>"},
        },
        "deadlines_seconds": {"initialize": _SQL_LIMIT, "sql": _SQL_LIMIT, "publish": _PUBLISH_LIMIT,
                              "worker_ready": _WORKER_LIMIT, "checkpoint": _CHECKPOINT_LIMIT,
                              "redelivery": _REDELIVERY_LIMIT, "worker_exit": _EXIT_LIMIT,
                              "run": _RUN_LIMIT, "cleanup": _CLEANUP_LIMIT},
    })
    store = Store(lab.db_dsn)
    queue = f"retry-lab-{spec.run_id}"
    status, reason = RunStatus.INCOMPLETE, None

    def readback(name: str) -> dict:
        state = store.readback(spec.run_id, spec.scenario, deadline=phase_deadline(name, _SQL_LIMIT))
        trace.append("readback_observed", {
            "phase": name, "state": state, "provenance": "independent_postgresql",
        })
        readbacks.append(len(trace.events))
        return state

    def start_worker(worker_id: str, fault: str | None = None) -> Worker:
        deadline = phase_deadline("worker_ready", _WORKER_LIMIT)
        remaining(deadline)
        worker = Worker(lab, spec, queue, worker_id, fault=fault)
        worker_set.append(worker)
        worker.expect(trace, "worker_ready", remaining(deadline))
        return worker

    def finish(worker: Worker, *, force: bool) -> bool:
        return worker.finish(trace, force=force, wait=remaining(phase_deadline("worker_exit", _EXIT_LIMIT)))

    try:
        store.initialize(spec.run_id, spec.scenario, seed, mode=spec.mode,
                         deadline=phase_deadline("initialize", _SQL_LIMIT))
        attempt = uuid4().hex
        published = {"attempt_id": attempt, "event_id": envelope.event_id,
                     "operation_id": envelope.operation_id, "destination": queue}
        trace.append("publish_attempted", published)
        try:
            wait = remaining(phase_deadline("publish", _PUBLISH_LIMIT))
            result = asyncio.run(_publish(lab, queue, envelope, attempt, wait))
        except Exception as error:
            trace.append("publish_failed", {**published, "status": "unknown",
                                            "error_type": type(error).__name__})
            raise IncompleteRun(f"Publisher confirmation is unknown. {_INSPECT_FIRST}") from error
        if result.status != PublishStatus.CONFIRMED:
            trace.append("publish_failed", {**published, "status": result.status.value})
            raise IncompleteRun(f"A routed persistent publish was not confirmed. {_INSPECT_FIRST}")
        trace.append("publish_confirmed", {**published, "status": result.status.value})

        first = start_worker("worker-1", spec.fault)
        delivery = expect(first, "delivery_received", _WORKER_LIMIT)
        if delivery["redelivered"] or delivery["body_sha256"] != sha256(envelope.to_bytes()).hexdigest():
            raise IncompleteRun(f"First broker delivery does not match the confirmed publish. {_INSPECT_FIRST}")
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
        deadline = phase_deadline("redelivery", _REDELIVERY_LIMIT)
        replay = replacement.expect(trace, "delivery_received", remaining(deadline))
        if not replay["redelivered"] or any(
            replay[key] != delivery[key] for key in ("event_id", "operation_id", "body_sha256")
        ):
            raise IncompleteRun(f"Replacement did not receive the matching broker redelivery. {_INSPECT_FIRST}")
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
    except TimeoutError:
        reason = f"Deadline expired during {phase}. {_INSPECT_FIRST}"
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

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

from .contracts import ContractError, Envelope, ProtectionMode, PublishStatus, RunReport, RunSpec, RunStatus
from .environment import LabEndpoints, LabEnvironment
from .store import Store
from .trace import Trace, create_output, dependency_identity, source_identity, write_comparison, write_run
from .transports.rabbitmq import RabbitTransport


_RUN_LIMIT = 120.0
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
            raise IncompleteRun(f"Timed out awaiting {kind}.")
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
            raise IncompleteRun("Worker exit could not be confirmed before the deadline.")
        code = self._process.exitcode
        forced = requested and code == -signal.SIGKILL
        trace.append("worker_exited", {"worker_id": self.worker_id,
                                      "exit_code": code, "forced": forced})
        self._reader.close()
        self._process.close()
        self.closed = True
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
    except (OSError, ValueError, KeyError, TypeError):
        raise ContractError("scenario fixture is missing or invalid") from None
    return data, seed, envelope


async def _publish(lab: LabEndpoints, queue: str, envelope: Envelope,
                   attempt: str, wait: float):
    async with asyncio.timeout(wait):
        async with RabbitTransport(lab.amqp_url, queue) as broker:
            return await broker.publish(envelope, attempt_id=attempt, timeout=wait)


def _matches_expected(spec: RunSpec, original: dict, final: dict,
                      first_result: dict, next_result: dict) -> bool:
    if spec.scenario == "scheduling":
        same_booking = (
            len(original["appointments"]) == len(final["appointments"]) == 1
            and original["appointments"] == final["appointments"]
            and len(original["allocations"]) == len(final["allocations"]) == 4
            and original["allocations"] == final["allocations"]
        )
        if spec.mode == ProtectionMode.NAIVE:
            return same_booking and next_result["result"]["status"] == "resource_conflict"
        return (
            same_booking and len(final["receipts"]) == len(final["results"]) == 1
            and first_result["result"] == next_result["result"] == final["results"][0]["result"]
            and next_result["result"]["appointment_id"] == final["appointments"][0]["appointment_id"]
            and next_result["disposition"] == "replayed"
        )
    if original["stock"] != 9 or len(original["reservations"]) != 1:
        return False
    if spec.mode == ProtectionMode.NAIVE:
        return (final["stock"] == 8
                and len({row["reservation_id"] for row in final["reservations"]}) == 2)
    return (
        final["stock"] == 9 and final["reservations"] == original["reservations"]
        and len(final["receipts"]) == len(final["results"]) == 1
        and first_result["result"] == next_result["result"] == final["results"][0]["result"]
        and next_result["disposition"] == "replayed"
    )


def _observe_run(spec: RunSpec, root: Path, lab: LabEndpoints, *, omit_checkpoint: bool = False) -> RunReport:
    raw, seed, envelope = _load_fixture(root, spec)
    trace = Trace(spec)
    worker_set = []
    readbacks = []
    limit = monotonic() + _RUN_LIMIT

    def budget(cap: float) -> float:
        remaining = min(cap, limit - monotonic())
        if remaining <= 0:
            raise IncompleteRun("Run budget expired.")
        return remaining

    trace.append("run_started", {
        "source": source_identity(root), "dependencies": dependency_identity(root),
        "images": lab.images, "fixture_sha256": sha256(raw).hexdigest(),
        "namespace": spec.run_id, "fault": spec.fault,
        "invocation": {
            "command": "retry-lab compare" if spec.comparison_id else "retry-lab run",
            "arguments": {"project": spec.project, "scenario": spec.scenario,
                          "mode": spec.mode.value, "output": "<fresh-output>"},
        },
        "deadlines_seconds": {"publish": 10, "worker_ready": 15, "checkpoint": 15,
                              "redelivery": 15, "worker_exit": 5, "run": 120},
    })
    store = Store(lab.db_dsn)
    queue = f"retry-lab-{spec.run_id}"
    status, reason = RunStatus.INCOMPLETE, None

    def readback(phase: str) -> dict:
        budget(5)
        state = store.readback(spec.run_id, spec.scenario)
        trace.append("readback_observed", {
            "phase": phase, "state": state, "provenance": "independent_postgresql",
        })
        readbacks.append(len(trace.events))
        return state

    def start_worker(worker_id: str, fault: str | None = None) -> Worker:
        worker = Worker(lab, spec, queue, worker_id, fault=fault)
        worker_set.append(worker)
        worker.expect(trace, "worker_ready", budget(15))
        return worker

    try:
        store.initialize(spec.run_id, spec.scenario, seed)
        attempt = uuid4().hex
        published = {"attempt_id": attempt, "event_id": envelope.event_id,
                     "operation_id": envelope.operation_id, "destination": queue}
        trace.append("publish_attempted", published)
        try:
            result = asyncio.run(_publish(lab, queue, envelope, attempt, budget(10)))
        except Exception as error:
            trace.append("publish_failed", {**published, "status": "unknown",
                                            "error_type": type(error).__name__})
            raise IncompleteRun("Publisher confirmation is unknown. The request was not republished.") from error
        if result.status != PublishStatus.CONFIRMED:
            trace.append("publish_failed", {**published, "status": result.status.value})
            raise IncompleteRun("A routed persistent publish was not confirmed.")
        trace.append("publish_confirmed", {**published, "status": result.status.value})

        first = start_worker("worker-1", spec.fault)
        delivery = first.expect(trace, "delivery_received", budget(15))
        if delivery["redelivered"] or delivery["body_sha256"] != sha256(envelope.to_bytes()).hexdigest():
            raise IncompleteRun("First broker delivery does not match the confirmed publish.")
        first_result = None
        if spec.fault == _PRECOMMIT:
            checkpoint = first.expect(trace, "checkpoint_observed", budget(15))
            if checkpoint["name"] != _PRECOMMIT or checkpoint["preceding"] != "writes_staged":
                raise IncompleteRun("The precommit barrier did not witness staged writes.")
            if not first.finish(trace, force=True, wait=budget(5)):
                raise IncompleteRun("The supervisor did not observe the intended forced worker exit.")
            original = readback("after_exit_before_restart")
        else:
            first.expect(trace, "commit_observed", budget(15))
            first_result = first.expect(trace, "delivery_result", budget(15))
            if omit_checkpoint:
                # The test-only observer drops the event while the real worker stays parked.
                first.expect(trace, "checkpoint_observed", budget(15), record=False)
                first.expect(trace, "checkpoint_observed", budget(0.25))
            checkpoint = first.expect(trace, "checkpoint_observed", budget(15))
            if checkpoint["name"] != _POSTCOMMIT or checkpoint["preceding"] != "outer_commit":
                raise IncompleteRun("The postcommit barrier did not witness the outer commit.")
            original = readback("at_checkpoint")
            if not first.finish(trace, force=True, wait=budget(5)):
                raise IncompleteRun("The supervisor did not observe the intended forced worker exit.")

        replacement = start_worker("worker-2")
        replay = replacement.expect(trace, "delivery_received", budget(15))
        if not replay["redelivered"] or any(
            replay[key] != delivery[key] for key in ("event_id", "operation_id", "body_sha256")
        ):
            raise IncompleteRun("Replacement did not receive the matching broker redelivery.")
        replacement.expect(trace, "commit_observed", budget(15))
        next_result = replacement.expect(trace, "delivery_result", budget(15))
        replacement.expect(trace, "ack_attempted", budget(15))
        final = readback("after_recovery")
        replacement.finish(trace, force=False, wait=budget(5))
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
            valid = _matches_expected(spec, original, final, first_result, next_result)
        status = RunStatus.VERIFIED if valid else RunStatus.FAILED
        if status == RunStatus.FAILED:
            reason = "Independent committed results differ from the scenario fixture expectations."
    except IncompleteRun as error:
        reason = str(error)
    except Exception as error:
        reason = f"Execution stopped before complete proof ({type(error).__name__})."
    finally:
        for worker in worker_set:
            if not worker.closed:
                try:
                    worker.finish(trace, force=True, wait=5)
                except IncompleteRun:
                    status, reason = RunStatus.INCOMPLETE, "Owned worker cleanup could not be confirmed."
    trace.append("run_finished", {"status": status.value, "reason": reason})
    return RunReport(spec, status, tuple(trace.events), tuple(readbacks), reason)


def run_scenario(spec: RunSpec, *, root: Path | None = None) -> RunReport:
    root = (root or Path.cwd()).resolve()
    _load_fixture(root, spec)
    return _observe_run(spec, root, LabEnvironment(root).get(spec.project))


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
    _load_fixture(root, specs[0])
    output = create_output(Path(output), root)
    lab = LabEnvironment(root).get(project)
    reports = []
    for spec in specs:
        report = _observe_run(spec, root, lab, omit_checkpoint=_omit_checkpoint)
        reports.append(report)
        if report.status == RunStatus.INCOMPLETE:
            break
    return write_comparison(output, scenario, comparison_id, reports)


def run_to_output(spec: RunSpec, output: Path, *, root: Path | None = None) -> dict:
    root = (root or Path.cwd()).resolve()
    _load_fixture(root, spec)
    output = create_output(Path(output), root)
    return write_run(output, run_scenario(spec, root=root))

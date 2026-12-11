"""Structural and integrity checks for synthetic broker comparison evidence."""

from dataclasses import replace
from hashlib import sha256
import json
import os

import pytest

from retry_lab import comparison_evidence as evidence
from retry_lab.contracts import ProtectionMode, RunReport, RunSpec, RunStatus
from retry_lab.trace import Trace, write_broker_comparison


_SOURCE = {"revision": "a" * 40, "working_tree": "clean"}
_FIXTURE = "b" * 64
_SLOTS = tuple((broker, mode) for broker in ("rabbitmq", "jetstream") for mode in ProtectionMode)


def _image(name):
    return {
        "reference": f"docker.io/library/{name}:test@sha256:" + "d" * 64,
        "image_id": "sha256:" + "e" * 64,
        "platform": "linux/arm64",
    }


def _report(broker="rabbitmq", mode=ProtectionMode.PROTECTED, *,
            run_id=None, destination=None, status=RunStatus.VERIFIED, reason=None,
            stock=10):
    run_id = run_id or f"{broker}-{mode.value}"
    spec = RunSpec("fixture-project", run_id, "inventory", mode,
                   transport=broker, comparison_id="comparison")
    destination = destination or spec.broker_destination
    trace = Trace(spec, version=2)
    packages = {"aio-pika": "10.2.3", "aiormq": "7.2.6", "psycopg": "3.3.10"}
    if broker == "jetstream":
        packages["nats-py"] = "2.17.0"
    trace.append("run_started", {
        "namespace": run_id, "source": _SOURCE, "fixture_sha256": _FIXTURE,
        "fault": "postcommit-preack", "destination": destination,
        "seed": {"item_id": "stock", "stock": 10},
        "request": {"event_id": "event", "operation_id": "intent", "operation_type": "reserve_inventory",
                    "payload": {"item_id": "stock", "quantity": 1}},
        "invocation": {"command": "retry-lab compare-brokers",
                       "arguments": {"project": spec.project, "output": "<fresh-output>"}},
        "dependencies": {"python": "3.11.13", "interpreter": "CPython", "platform": "Darwin",
                         "architecture": "arm64", "packages": packages, "uv_lock_sha256": "c" * 64},
        "images": {"postgres": _image("postgres"), "rabbitmq": _image("rabbitmq"), "nats": _image("nats")},
        "deadlines_seconds": {"initialize": 5, "sql": 5, "publish": 10, "worker_ready": 15,
                              "first_delivery": 15, "checkpoint": 15, "redelivery": 45,
                              "handling": 15, "worker_exit": 5, "run": 150, "cleanup": 5},
    })
    trace.append("readback_observed", {
        "phase": "initial", "provenance": "independent_postgresql", "namespace": run_id,
        "state": {"item_id": "stock", "stock": stock, "reservations": [], "receipts": [],
                  "results": [], "conflicts": []},
    })
    publish = {"attempt_id": "attempt", "event_id": "event", "operation_id": "intent",
               "destination": destination}
    trace.append("publish_attempted", publish)
    published = {"routed": True} if broker == "rabbitmq" else {
        "stream": destination["stream"], "stream_sequence": 1, "duplicate": False,
    }
    trace.append("publish_confirmed", {**publish, "status": "confirmed", "native": published})
    delivery = {"channel_tag": 1, "redelivered": False} if broker == "rabbitmq" else {
        "stream": destination["stream"], "consumer": destination["consumer"],
        "stream_sequence": 1, "consumer_sequence": 1, "delivery_count": 1,
    }
    trace.append("delivery_received", {
        "worker_id": "first-worker", "event_id": "event", "operation_id": "intent",
        "body_sha256": "f" * 64, "native": delivery,
    })
    trace.append("run_finished", {"status": status.value, "reason": reason})
    return RunReport(spec, status, tuple(trace.events), (2,), reason)


def _write(root, reports=None, *, unstarted=None):
    return write_broker_comparison(
        root, "comparison", [_report(broker, mode) for broker, mode in _SLOTS] if reports is None else reports,
        source=_SOURCE, fixture_sha256=_FIXTURE, unstarted=unstarted,
    )


def _json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def test_v2_trace_records_broker_in_its_own_envelope():
    trace = Trace(RunSpec("fixture-project", "scope", "inventory", ProtectionMode.PROTECTED,
                          transport="jetstream", comparison_id="comparison"), version=2)
    trace.append("worker_ready", {"worker_id": "worker"})
    row, = trace.events
    assert row["schema_version"] == 2 and row["broker"] == "jetstream"
    assert row["comparison_id"] == "comparison" and row["run_id"] == "scope"


def test_v2_indexes_four_independently_attributed_trials(tmp_path):
    index = _write(tmp_path)
    assert index == evidence.load_broker_index(tmp_path)
    assert index["schema_version"] == 2
    assert set(index["slots"]) == {"rabbitmq", "jetstream"}
    for broker, mode in _SLOTS:
        assert set(index["slots"][broker]) == {"naive", "protected"}
        slot = index["slots"][broker][mode]
        manifest, rows = evidence.load_broker_trial(tmp_path, index, broker, mode)
        assert manifest["run_id"] == slot["run_id"] == f"{broker}-{mode}"
        assert manifest["destination"] == slot["destination"]
        assert manifest["readback_refs"] == [2]
        assert slot["manifest"]["path"] == f"trials/{broker}/{mode}.manifest.json"
        assert all((row["schema_version"], row["broker"], row["mode"]) == (2, broker, mode) for row in rows)


def test_unstarted_slots_keep_their_reasons_and_failed_sibling(tmp_path):
    report = _report(status=RunStatus.FAILED, reason="Initial stock was unexpected.", stock=8)
    missing = {slot: "Project readiness expired." for slot in _SLOTS if slot != ("rabbitmq", ProtectionMode.PROTECTED)}
    index = _write(tmp_path, [report], unstarted=missing)
    assert index["status"] == "incomplete"
    failed = index["slots"]["rabbitmq"]["protected"]
    assert failed["status"] == "failed"
    assert failed["contradictions"] == ["Initial stock was unexpected."]
    assert evidence.load_broker_trial(tmp_path, index, "rabbitmq", "protected")[1][1]["details"]["state"]["stock"] == 8
    for broker, mode in missing:
        slot = index["slots"][broker][mode]
        assert slot["status"] == "unstarted"
        assert slot["run_id"] is None and slot["manifest"] is None and slot["trace"] is None
        assert slot["reason"] == "Project readiness expired."
        assert evidence.load_broker_trial(tmp_path, index, broker, mode) is None


@pytest.mark.parametrize("problem", ("duplicate-slot", "repeated-run", "repeated-destination", "unspecified-slot"))
def test_writer_refuses_colliding_or_unaccounted_slots(tmp_path, problem):
    reports = [_report(broker, mode) for broker, mode in _SLOTS]
    if problem == "duplicate-slot":
        reports.append(_report("jetstream", ProtectionMode.NAIVE))
    elif problem == "repeated-run":
        reports[-1] = _report("jetstream", ProtectionMode.PROTECTED, run_id=reports[0].spec.run_id)
    elif problem == "repeated-destination":
        reports[-1] = _report("jetstream", ProtectionMode.PROTECTED,
                              destination=reports[-2].observations[0]["details"]["destination"])
    else:
        reports.pop()
    with pytest.raises(evidence.EvidenceError):
        _write(tmp_path, reports)
    assert not (tmp_path / "comparison.json").exists()


@pytest.mark.parametrize("change", ("unknown-broker", "unknown-mode", "missing-mode", "repeat-key",
                                    "reused-run", "reused-destination", "unstarted-without-reason"))
def test_index_requires_exact_matrix_and_unique_attribution(tmp_path, change):
    index = _write(tmp_path)
    path = tmp_path / "comparison.json"
    slots = index["slots"]
    if change == "repeat-key":
        path.write_text(path.read_text().replace('"rabbitmq": {', '"rabbitmq": {}, "rabbitmq": {', 1))
    else:
        if change == "unknown-broker":
            slots["other"] = slots.pop("rabbitmq")
        elif change == "unknown-mode":
            slots["rabbitmq"]["custom"] = slots["rabbitmq"].pop("naive")
        elif change == "missing-mode":
            slots["rabbitmq"].pop("naive")
        elif change == "reused-run":
            slots["rabbitmq"]["naive"]["run_id"] = slots["jetstream"]["protected"]["run_id"]
        elif change == "reused-destination":
            slots["jetstream"]["naive"]["destination"] = slots["jetstream"]["protected"]["destination"]
        else:
            slots["rabbitmq"]["naive"] = {
                "status": "unstarted", "reason": None, "run_id": None, "destination": None,
                "manifest": None, "trace": None, "gaps": [], "contradictions": [],
            }
        _json(path, index)
    with pytest.raises(evidence.EvidenceError):
        evidence.load_broker_index(tmp_path)


@pytest.mark.parametrize("field,value", (
    ("broker", "jetstream"), ("mode", "naive"), ("run_id", "outside-run"),
    ("comparison_id", "outside-comparison"), ("seq", True), ("elapsed_ms", -1),
    ("observed_at_utc", "2026-12-10T12:30:00-06:00"),
))
def test_broker_trace_rejects_wrong_or_invalid_observation_attribution(tmp_path, field, value):
    report = _report()
    rows = list(report.observations)
    rows[1] = {**rows[1], field: value}
    report = replace(report, observations=tuple(rows))
    missing = {slot: "Not started while inspecting the scope." for slot in _SLOTS
               if slot != ("rabbitmq", ProtectionMode.PROTECTED)}
    with pytest.raises(evidence.EvidenceError):
        _write(tmp_path, [report], unstarted=missing)


def test_native_delivery_types_cannot_be_substituted(tmp_path):
    report = _report("jetstream")
    report.observations[4]["details"]["native"] = {"channel_tag": 1, "redelivered": False}
    missing = {slot: "Not started while inspecting the scope." for slot in _SLOTS
               if slot != ("jetstream", ProtectionMode.PROTECTED)}
    with pytest.raises(evidence.EvidenceError):
        _write(tmp_path, [report], unstarted=missing)


@pytest.mark.parametrize("attempt", ("missing-hash", "wrong-hash", "absent-file", "parent",
                                      "absolute", "symlink-file", "symlink-dir", "fifo", "directory", "oversized"))
def test_artifact_boundary_rejects_unsafe_or_unverifiable_files(tmp_path, attempt):
    root = tmp_path / "evidence"
    root.mkdir()
    raw = b"known artifact\n"
    ref = {"path": "readable", "sha256": sha256(raw).hexdigest()}
    location = root / "readable"
    location.write_bytes(raw)
    assert evidence.read_artifact(root, ref) == raw
    if attempt == "missing-hash":
        del ref["sha256"]
    elif attempt == "wrong-hash":
        ref["sha256"] = "0" * 64
    elif attempt == "absent-file":
        ref["path"] = "absent"
    elif attempt in ("parent", "absolute"):
        outside = tmp_path / "outside"
        outside.write_bytes(raw)
        ref["path"] = "../outside" if attempt == "parent" else str(outside)
    elif attempt == "symlink-file":
        (root / "alias").symlink_to(location)
        ref["path"] = "alias"
    elif attempt == "symlink-dir":
        (root / "real").mkdir()
        (root / "real" / "readable").write_bytes(raw)
        (root / "alias").symlink_to(root / "real")
        ref["path"] = "alias/readable"
    elif attempt == "fifo":
        os.mkfifo(root / "pipe")
        ref["path"] = "pipe"
    elif attempt == "directory":
        (root / "subdirectory").mkdir()
        ref["path"] = "subdirectory"
    else:
        raw = b"x" * (2 * 1024 * 1024)
        location.write_bytes(raw)
        ref["sha256"] = sha256(raw).hexdigest()
    with pytest.raises(evidence.EvidenceError):
        evidence.read_artifact(root, ref)


def test_tampered_trial_is_unavailable_without_hiding_valid_sibling(tmp_path):
    index = _write(tmp_path)
    path = tmp_path / index["slots"]["jetstream"]["naive"]["trace"]["path"]
    path.write_bytes(path.read_bytes() + b"invalid\n")
    loaded = evidence.load_broker_index(tmp_path)
    with pytest.raises(evidence.EvidenceError, match="digest"):
        evidence.load_broker_trial(tmp_path, loaded, "jetstream", "naive")
    manifest, _ = evidence.load_broker_trial(tmp_path, loaded, "rabbitmq", "protected")
    assert manifest["run_id"] == "rabbitmq-protected"


def test_export_interrupted_before_index_is_unavailable(tmp_path, monkeypatch):
    write_artifact = evidence._write_artifact

    def interrupted(root, name, data):
        if name == "report.md":
            raise OSError("simulated interrupted export")
        return write_artifact(root, name, data)

    monkeypatch.setattr(evidence, "_write_artifact", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        _write(tmp_path)
    assert (tmp_path / "trials" / "rabbitmq" / "protected.manifest.json").exists()
    assert not (tmp_path / "comparison.json").exists()
    with pytest.raises(evidence.EvidenceError):
        evidence.load_broker_index(tmp_path)


def test_v1_trace_shape_and_legacy_writer_are_preserved(tmp_path):
    from retry_lab.trace import write_run

    spec = RunSpec("fixture-project", "run", "inventory", ProtectionMode.NAIVE)
    trace = Trace(spec)
    trace.append("run_started", {"source": _SOURCE})
    row, = trace.events
    assert row["schema_version"] == 1 and "broker" not in row
    output = write_run(tmp_path, RunReport(spec, RunStatus.INCOMPLETE, tuple(trace.events)))
    assert output["trace"]["path"] == "naive.jsonl"
    assert output["manifest"]["path"] == "naive.manifest.json"

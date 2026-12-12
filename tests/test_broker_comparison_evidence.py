"""Structural and integrity checks for synthetic broker comparison evidence."""

from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import signal

import pytest

from retry_lab import comparison_evidence as evidence
from retry_lab import report as verification
from retry_lab.contracts import Envelope, ProtectionMode, RunReport, RunSpec, RunStatus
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
            stock=10, checkpoint_stock=9, final_stock=None, checkpoint_rows=True, final_rows=True, receipt="confirmed"):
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
    identity = {"event_id": "event", "operation_id": "intent"}
    body = Envelope(run_id, "inventory", "event", "intent", "reserve_inventory",
                    {"item_id": "stock", "quantity": 1}).to_bytes()
    body_hash = sha256(body).hexdigest()
    original = {"reservation_id": "reservation-first", "item_id": "stock",
                "operation_id": "intent", "quantity": 1}
    second = {**original, "reservation_id": "reservation-second"}
    original_result = {"status": "reserved", "reservation_id": original["reservation_id"]}
    operation_result = {"operation_type": "reserve_inventory", "operation_id": "intent",
                        "result": original_result}
    event_receipt = {**identity, "operation_type": "reserve_inventory", "logical_consumer_id": "retry-lab"}
    protected = mode == ProtectionMode.PROTECTED

    def worker_event(event, worker_id, **details):
        trace.append(event, {**identity, "worker_id": worker_id, **details})

    def snapshot(phase, quantity, reservations):
        trace.append("readback_observed", {
            "phase": phase, "namespace": run_id, "provenance": "independent_postgresql",
            "state": {"item_id": "stock", "stock": quantity, "reservations": reservations,
                      "receipts": [event_receipt] if protected else [],
                      "results": [operation_result] if protected else [], "conflicts": []},
        })

    trace.append("worker_ready", {"worker_id": "first-worker"})
    worker_event("delivery_received", "first-worker", body_sha256=body_hash, native=delivery)
    worker_event("commit_observed", "first-worker", boundary="outer_transaction")
    worker_event("delivery_result", "first-worker", result=original_result, disposition="applied")
    worker_event("checkpoint_observed", "first-worker", name="postcommit-preack", preceding="outer_commit")
    snapshot("at_checkpoint", checkpoint_stock, [original] if checkpoint_rows else [])
    trace.append("worker_exited", {"worker_id": "first-worker", "exit_code": -signal.SIGKILL, "forced": True})
    trace.append("worker_ready", {"worker_id": "replacement"})
    replay = ({**delivery, "redelivered": True} if broker == "rabbitmq" else
              {**delivery, "consumer_sequence": 2, "delivery_count": 2})
    worker_event("delivery_received", "replacement", body_sha256=body_hash, native=replay)
    worker_event("commit_observed", "replacement", boundary="outer_transaction")
    next_result = original_result if protected else {**original_result, "reservation_id": second["reservation_id"]}
    worker_event("delivery_result", "replacement", result=next_result,
                 disposition="replayed" if protected else "applied")
    worker_event("ack_attempted", "replacement", broker_receipt="unknown")
    if broker == "jetstream" and receipt is not None:
        worker_event("ack_receipt", "replacement", broker_receipt=receipt)
    recovered = [original] if protected else [original, second]
    quantity = (9 if protected else 8) if final_stock is None else final_stock
    snapshot("after_recovery", quantity, recovered if final_rows else [])
    trace.append("worker_exited", {"worker_id": "replacement", "exit_code": 0, "forced": False})
    trace.append("run_finished", {"status": status.value, "reason": reason})
    refs = tuple(row["seq"] for row in trace.events if row["event_type"] == "readback_observed")
    return RunReport(spec, status, tuple(trace.events), refs, reason)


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
        assert manifest["readback_refs"] == [2, 10, 18 if broker == "jetstream" else 17]
        assert slot["manifest"]["path"] == f"trials/{broker}/{mode}.manifest.json"
        assert all((row["schema_version"], row["broker"], row["mode"]) == (2, broker, mode) for row in rows)


def test_unstarted_slots_keep_their_reasons_and_failed_sibling(tmp_path):
    report = _report(status=RunStatus.FAILED, reason="Checkpoint stock was unexpected.", checkpoint_stock=8)
    missing = {slot: "Project readiness expired." for slot in _SLOTS if slot != ("rabbitmq", ProtectionMode.PROTECTED)}
    index = _write(tmp_path, [report], unstarted=missing)
    assert index["status"] == "incomplete"
    failed = index["slots"]["rabbitmq"]["protected"]
    assert failed["status"] == "failed"
    assert any("checkpoint" in issue.lower() for issue in failed["contradictions"])
    assert evidence.load_broker_trial(tmp_path, index, "rabbitmq", "protected")[1][9]["details"]["state"]["stock"] == 8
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
    _events(report, "delivery_received")[0]["details"]["native"] = {"channel_tag": 1, "redelivered": False}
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


def _events(report, kind):
    return [row for row in report.observations if row["event_type"] == kind]


def _manifest(report):
    spec = report.spec
    return {
        "schema_version": 2, "scenario": spec.scenario, "comparison_id": spec.comparison_id,
        "run_id": spec.run_id, "broker": spec.transport, "mode": spec.mode.value,
        "destination": spec.broker_destination, "status": report.status.value, "reason": report.reason,
        "started": report.observations[0]["details"], "readback_refs": list(report.readback_refs),
    }


def _with_observations(report, rows):
    updated = tuple({**row, "seq": index} for index, row in enumerate(rows, 1))
    refs = tuple(row["seq"] for row in updated if row["event_type"] == "readback_observed")
    return replace(report, observations=updated, readback_refs=refs)


def _verified_trial(report, *, live=False):
    rows = list(report.observations[:-1] if live else report.observations)
    return verification.verify_broker_trial(_manifest(report), rows, live=live)


@pytest.mark.parametrize("broker,mode", _SLOTS)
def test_complete_trial_separates_the_publication_deliveries_readbacks_and_ack(broker, mode):
    report = _report(broker, mode)
    result = _verified_trial(report, live=True)
    assert result["status"] == "verified"
    assert result["proof"]["publication"]["attempt_seq"] == 3
    assert result["proof"]["publication"]["acceptance_seq"] == 4
    assert len(result["proof"]["deliveries"]) == 2
    application = result["proof"]["application_results"]
    assert [row["seq"] for row in application] == [8, 15]
    assert application[1]["result"]["reservation_id"] == (
        "reservation-first" if mode == ProtectionMode.PROTECTED else "reservation-second"
    )
    assert set(result["proof"]["readbacks"]) == {"initial", "at_checkpoint", "after_recovery"}
    assert result["proof"]["acknowledgment"]["receipt"] == ("confirmed" if broker == "jetstream" else "unknown")


@pytest.mark.parametrize("receipt", (None, "unknown"))
def test_jetstream_ack_confirmation_is_optional(receipt):
    result = _verified_trial(_report("jetstream", receipt=receipt))
    assert result["status"] == "verified"
    assert result["proof"]["acknowledgment"]["receipt"] == "unknown"


@pytest.mark.parametrize("evidence_change", ("extra-publish", "suppressed-publish", "extra-delivery",
                                            "missing-checkpoint", "missing-final-readback", "missing-ack"))
def test_causal_gaps_remain_unknown_even_with_expected_inventory(evidence_change):
    report = _report("jetstream")
    rows = list(report.observations)
    if evidence_change in ("extra-publish", "suppressed-publish"):
        attempt = _events(report, "publish_attempted")[0]
        rows.insert(3, {**attempt, "details": {**attempt["details"], "attempt_id": "other-attempt"}})
        if evidence_change == "suppressed-publish":
            confirm = _events(report, "publish_confirmed")[0]
            confirm["details"]["native"]["duplicate"] = True
    elif evidence_change == "extra-delivery":
        rows.insert(13, dict(_events(report, "delivery_received")[1]))
    elif evidence_change == "missing-checkpoint":
        rows.remove(_events(report, "checkpoint_observed")[0])
    elif evidence_change == "missing-final-readback":
        rows.remove(_events(report, "readback_observed")[2])
    else:
        rows.remove(_events(report, "ack_attempted")[0])
    result = _verified_trial(_with_observations(report, rows))
    assert result["status"] == "incomplete"
    assert result["committed_effect"] == "unknown"
    assert result["gaps"] and not result["contradictions"]


@pytest.mark.parametrize("change", ("stream-sequence", "durable-consumer", "delivery-count",
                                    "consumer-sequence", "body", "constant-wrong-body", "operation"))
def test_native_delivery_and_envelope_identity_substitution_are_incomplete(change):
    report = _report("jetstream")
    first, replay = (row["details"] for row in _events(report, "delivery_received"))
    if change == "stream-sequence":
        replay["native"]["stream_sequence"] = 9
    elif change == "durable-consumer":
        replay["native"]["consumer"] = "other-consumer"
    elif change == "delivery-count":
        replay["native"]["delivery_count"] = 3
    elif change == "consumer-sequence":
        replay["native"]["consumer_sequence"] = 1
    elif change in ("body", "constant-wrong-body"):
        replay["body_sha256"] = "9" * 64
        if change == "constant-wrong-body":
            first["body_sha256"] = replay["body_sha256"]
    else:
        replay["operation_id"] = "other-operation"
    assert _verified_trial(report)["status"] == "incomplete"


@pytest.mark.parametrize("mode", tuple(ProtectionMode))
@pytest.mark.parametrize("changes,phase", (
    ({"checkpoint_stock": 8}, "checkpoint"), ({"final_stock": 3}, "recovery"),
    ({"checkpoint_rows": False}, "checkpoint"), ({"final_rows": False}, "recovery"),
))
def test_well_typed_independent_stock_and_row_contradictions_fail_complete_trial(mode, changes, phase):
    result = _verified_trial(_report(mode=mode, **changes))
    assert result["status"] == "failed"
    assert result["gaps"] == []
    assert any(phase in issue.lower() for issue in result["contradictions"])


@pytest.mark.parametrize("phase", ("at_checkpoint", "after_recovery"))
def test_invalid_independent_readback_namespace_prevents_attributing_the_values(phase):
    report = _report()
    snapshot = next(row for row in _events(report, "readback_observed") if row["details"]["phase"] == phase)
    snapshot["details"]["namespace"] = "someone-else"
    snapshot["details"]["state"]["stock"] = 0
    result = _verified_trial(report, live=True)
    assert result["status"] == "incomplete"
    assert result["committed_effect"] == "unknown"
    assert not result["contradictions"]


def _comparison_input(reports):
    slots = {broker: {} for broker in ("rabbitmq", "jetstream")}
    trials = {}
    for report in reports:
        manifest = _manifest(report)
        key = (manifest["broker"], manifest["mode"])
        trials[key] = (manifest, list(report.observations))
        slots[key[0]][key[1]] = {"status": manifest["status"], "run_id": manifest["run_id"]}
    index = {
        "schema_version": 2, "scenario": "inventory", "source": _SOURCE, "comparison_id": "comparison",
        "fixture_sha256": _FIXTURE, "fault": "postcommit-preack", "slots": slots,
    }
    return index, trials


@pytest.mark.parametrize("field", ("fixture", "fault", "source", "project", "postgres", "dependency", "broker-image"))
def test_comparison_does_not_infer_matching_run_identity(field):
    index, trials = _comparison_input([_report(broker, mode) for broker, mode in _SLOTS])
    manifest, _ = trials["jetstream", "naive"]
    started = manifest["started"]
    if field == "fixture":
        started["fixture_sha256"] = "9" * 64
    elif field == "fault":
        started["fault"] = "precommit"
    elif field == "source":
        started["source"] = {"revision": "b" * 40, "working_tree": "clean"}
    elif field == "project":
        started["invocation"]["arguments"]["project"] = "other-project"
    elif field == "postgres":
        started["images"]["postgres"]["image_id"] = "sha256:" + "0" * 64
    elif field == "dependency":
        started["dependencies"]["packages"]["psycopg"] = "3.3.9"
    else:
        started["images"]["nats"]["image_id"] = "sha256:" + "0" * 64
    result = verification.verify_broker_comparison(index, trials)
    assert result["status"] == "incomplete"
    assert result["gaps"]


def test_comparison_matches_canonical_inputs_across_distinct_request_ids():
    reports = [_report(broker, mode) for broker, mode in _SLOTS]
    separate = reports[-1]
    for row in separate.observations:
        details = row["details"]
        if row["event_type"] == "run_started":
            details["request"]["event_id"] = "separate-event"
            details["request"]["operation_id"] = "separate-intent"
        body = Envelope(separate.spec.run_id, "inventory", "separate-event", "separate-intent",
                        "reserve_inventory", {"item_id": "stock", "quantity": 1}).to_bytes()
        if "event_id" in details:
            details["event_id"] = "separate-event"
            details["operation_id"] = "separate-intent"
        if "body_sha256" in details:
            details["body_sha256"] = sha256(body).hexdigest()
        if row["event_type"] == "readback_observed":
            for key in ("reservations", "receipts", "results"):
                for fact in details["state"][key]:
                    fact["operation_id"] = "separate-intent"
                    if "event_id" in fact:
                        fact["event_id"] = "separate-event"
    index, trials = _comparison_input(reports)
    assert verification.verify_broker_comparison(index, trials)["status"] == "verified"


def test_incomplete_comparison_preserves_observed_contradictions():
    batches = [_report(broker, mode, checkpoint_stock=8 if broker == "rabbitmq" else 9)
               for broker, mode in _SLOTS]
    index, trials = _comparison_input(batches)
    trials.pop(("jetstream", "protected"))
    result = verification.verify_broker_comparison(
        index, trials, unavailable={("jetstream", "protected"): "The trial trace digest does not match."},
    )
    assert result["status"] == "incomplete"
    assert result["slots"]["jetstream"]["protected"]["committed_effect"] == "unknown"
    assert result["slots"]["rabbitmq"]["naive"]["status"] == "failed"
    assert any("checkpoint" in issue.lower() for issue in result["contradictions"])



def _ac07_reports():
    """Synthetic four-slot fixture with one fully observed wrong recovery result."""
    return [
        _report(broker, mode, final_stock=7, status=RunStatus.FAILED,
                reason="Independent committed results differ from the scenario fixture expectations.")
        if (broker, mode) == ("jetstream", ProtectionMode.PROTECTED) else _report(broker, mode)
        for broker, mode in _SLOTS
    ]


def test_complete_four_slots_fail_when_one_committed_outcome_contradicts_expectations(tmp_path):
    index, trials = _comparison_input(_ac07_reports())
    result = verification.verify_broker_comparison(index, trials)
    assert result["status"] == "failed"
    assert not result["gaps"]
    assert result["slots"]["jetstream"]["protected"]["proof"]["readbacks"]["after_recovery"]["stock"] == 7
    assert any("recovery" in issue.lower() for issue in result["contradictions"])
    exported = _write(tmp_path, _ac07_reports())
    assert exported["status"] == "failed"
    report = (tmp_path / "report.md").read_text()
    assert "Expected 9" in report
    assert "Application result at observation 15" in report
    assert 'reservation `reservation-first`' in report


def test_export_keeps_slot_artifacts_when_common_provenance_does_not_match(tmp_path):
    reports = [_report(broker, mode) for broker, mode in _SLOTS]
    reports[-1].observations[0]["details"]["fixture_sha256"] = "c" * 64
    exported = _write(tmp_path, reports)
    assert exported["status"] == "incomplete"
    saved = evidence.load_broker_index(tmp_path)
    manifest, rows = evidence.load_broker_trial(tmp_path, saved, "jetstream", "protected")
    assert manifest["started"]["fixture_sha256"] == "c" * 64
    assert _events(reports[-1], "worker_exited")[-1] in rows
    assert "fixture digest" in (tmp_path / "report.md").read_text()



@pytest.mark.parametrize("broker_receipt,status", (("unknown", "verified"), ("confirmed", "incomplete")))
def test_rabbitmq_separate_receipt_can_only_record_unknown(broker_receipt, status):
    report = _report("rabbitmq")
    attempt, = _events(report, "ack_attempted")
    rows = list(report.observations)
    rows.insert(attempt["seq"], {
        **attempt, "event_type": "ack_receipt",
        "details": {**attempt["details"], "broker_receipt": broker_receipt},
    })
    result = _verified_trial(_with_observations(report, rows))
    assert result["status"] == status
    if status == "verified":
        assert result["proof"]["acknowledgment"]["receipt"] == "unknown"
        assert result["proof"]["acknowledgment"]["receipt_seq"] == attempt["seq"] + 1


def _replay_cli(path, capsys):
    from retry_lab.__main__ import main

    code = main(["report", "--input", str(path)])
    stream = capsys.readouterr()
    return code, json.loads(stream.out)


def test_v2_offline_replay_has_identical_directory_and_index_results(tmp_path, capsys, monkeypatch):
    import socket

    _write(tmp_path)
    monkeypatch.setattr(socket, "create_connection", lambda *_a, **_k: pytest.fail("replay opened a socket"))
    code, result = _replay_cli(tmp_path, capsys)
    assert code == 0
    assert result["schema_version"] == 2 and result["view"] == "recorded_replay"
    assert result["status"] == "verified" and result["source_scope"] == "committed"
    assert result["slots"]["rabbitmq"]["protected"]["manifest"] == "trials/rabbitmq/protected.manifest.json"
    assert result["slots"]["jetstream"]["protected"]["proof"]["acknowledgment"]["receipt"] == "confirmed"
    assert result["slots"]["rabbitmq"]["naive"]["proof"]["acknowledgment"]["receipt"] == "unknown"
    alternate = tmp_path / "saved-index.json"
    (tmp_path / "comparison.json").rename(alternate)
    assert verification.read_comparison(alternate) == result


@pytest.mark.parametrize("kind", ("missing", "truncated", "bad-matrix", "duplicate-key"))
def test_v2_unavailable_index_uses_exit_two_without_attributing_slots(kind, tmp_path, capsys):
    index = _write(tmp_path)
    path = tmp_path / "comparison.json"
    if kind == "missing":
        path.unlink()
    elif kind == "truncated":
        path.write_text('{"schema_version":2,')
    elif kind == "bad-matrix":
        index["slots"]["rabbitmq"].pop("protected")
        _json(path, index)
    else:
        path.write_text(path.read_text().replace('"schema_version": 2', '"schema_version": 2, "schema_version": 2', 1))
    code, result = _replay_cli(path, capsys)
    assert code == 2 and result["status"] == "incomplete"
    assert result["view"] == "recorded_replay" and not result.get("slots") and not result.get("legs")
    assert any("index" in gap.lower() for gap in result["gaps"])


@pytest.mark.parametrize("kind", ("tampered-trace", "hash-valid-substitution"))
def test_bad_v2_slot_keeps_independent_sibling_proof_and_contradictions(kind, tmp_path, capsys):
    index = _write(tmp_path, _ac07_reports())
    selected = index["slots"]["rabbitmq"]["naive"]
    path = tmp_path / selected["trace"]["path"]
    if kind == "tampered-trace":
        path.write_bytes(path.read_bytes() + b"{}\n")
    else:
        foreign = index["slots"]["rabbitmq"]["protected"]
        transplant = (tmp_path / foreign["manifest"]["path"]).read_bytes()
        (tmp_path / selected["manifest"]["path"]).write_bytes(transplant)
        selected["manifest"]["sha256"] = sha256(transplant).hexdigest()
        _json(tmp_path / "comparison.json", index)
    code, result = _replay_cli(tmp_path, capsys)
    assert code == 2 and result["status"] == "incomplete"
    assert result["slots"]["rabbitmq"]["naive"]["committed_effect"] == "unknown"
    assert result["slots"]["rabbitmq"]["protected"]["status"] == "verified"
    assert result["slots"]["jetstream"]["protected"]["status"] == "failed"
    assert any("Recovery stock was 7" in issue for issue in result["contradictions"])


@pytest.mark.parametrize("summary_change", ("comparison-verdict", "comparison-reason", "slot-summary",
                                            "report-digest", "report-content", "report-application-result"))
def test_saved_v2_summary_must_agree_with_recomputed_proof(summary_change, tmp_path, capsys):
    index = _write(tmp_path)
    if summary_change == "comparison-verdict":
        index["status"] = "failed"
    elif summary_change == "comparison-reason":
        index["reason"] = "A claim unsupported by observations."
    elif summary_change == "slot-summary":
        index["slots"]["jetstream"]["protected"]["contradictions"].append("Claim unsupported by observations.")
    else:
        artifact = tmp_path / index["report"]["path"]
        raw = artifact.read_bytes()
        if summary_change == "report-application-result":
            raw = raw.replace(b"reservation " + bytes([96]) + b"reservation-first",
                              b"reservation " + bytes([96]) + b"invented-result", 1)
        else:
            raw = raw.replace(b"Verdict \xc2\xb7 verified", b"Verdict \xc2\xb7 failed")
        artifact.write_bytes(raw)
        if summary_change != "report-digest":
            index["report"]["sha256"] = sha256(raw).hexdigest()
    _json(tmp_path / "comparison.json", index)
    code, result = _replay_cli(tmp_path, capsys)
    assert code == 2 and result["status"] == "incomplete"
    assert result["slots"]["jetstream"]["protected"]["status"] == "verified"
    assert not result["contradictions"]
    assert any("recorded" in gap.lower() and ("summary" in gap.lower() or "report" in gap.lower()
                                             or "verdict" in gap.lower()) for gap in result["gaps"])


def test_v2_complete_observed_contradiction_has_exit_one(tmp_path, capsys):
    _write(tmp_path, _ac07_reports())
    code, result = _replay_cli(tmp_path, capsys)
    assert code == 1 and result["status"] == "failed"
    assert not result["gaps"] and result["view"] == "recorded_replay"
    assert any("Recovery stock was 7. Expected 9." in issue for issue in result["contradictions"])


@pytest.mark.parametrize("saved_phase", ("checkpoint_observed", "publish"))
def test_v2_missing_checkpoint_replays_observed_prefix_and_names_unknown_effect(saved_phase, tmp_path, capsys):
    report = _report("jetstream")
    reason = "Timed out awaiting checkpoint_observed. Inspect the retained evidence before retrying."
    finish = report.observations[-1]
    finish["details"] = {"status": "incomplete", "reason": reason, "phase": saved_phase}
    rows = [*report.observations[:8], _events(report, "worker_exited")[0], finish]
    report = _with_observations(replace(report, reason=reason, status=RunStatus.INCOMPLETE), rows)
    missing = {slot: "The checkpoint-loss test did not start this slot." for slot in _SLOTS
               if slot != ("jetstream", ProtectionMode.PROTECTED)}
    _write(tmp_path, [report], unstarted=missing)
    code, result = _replay_cli(tmp_path, capsys)
    assert code == 2 and result["status"] == "incomplete"
    trial = result["slots"]["jetstream"]["protected"]
    assert trial["incomplete_phase"] == "checkpoint"
    assert trial["committed_effect"] == "unknown"
    assert trial["proof"]["publication"]["acceptance_seq"] == 4
    assert "after_recovery" not in trial["proof"]["readbacks"]
    assert not result["contradictions"]
    if saved_phase == "publish":
        assert any("recorded incomplete phase" in gap.lower() for gap in result["gaps"])


@pytest.mark.parametrize("source", (
    {"revision": "a" * 40, "working_tree": "dirty"},
    {"revision": None, "working_tree": "unknown"},
))
def test_v2_replays_outcome_but_marks_unclean_source_as_diagnostic(source, tmp_path, capsys):
    reports = [_report(broker, mode) for broker, mode in _SLOTS]
    for report in reports:
        report.observations[0]["details"]["source"] = source
    write_broker_comparison(tmp_path, "comparison", reports, source=source, fixture_sha256=_FIXTURE)
    code, result = _replay_cli(tmp_path, capsys)
    assert code == 0 and result["status"] == "verified"
    assert result["source"] == source and result["source_scope"] == "diagnostic"



def test_v2_earlier_presentation_without_application_result_lines_still_verifies(tmp_path, capsys):
    index = _write(tmp_path)
    artifact = tmp_path / index["report"]["path"]
    lines = artifact.read_bytes().splitlines(keepends=True)
    results = [line for line in lines if line.startswith(b"- Application result at observation ")]
    assert len(results) == 8
    old_report = b"".join(line for line in lines if line not in results)
    artifact.write_bytes(old_report)
    index["report"]["sha256"] = sha256(old_report).hexdigest()
    _json(tmp_path / "comparison.json", index)
    code, result = _replay_cli(tmp_path, capsys)
    assert code == 0 and result["status"] == "verified"
    assert result["slots"]["rabbitmq"]["protected"]["proof"]["application_results"][1]["disposition"] == "replayed"


@pytest.mark.parametrize("later_cleanup", ("missing-exit", "abnormal-exit"))
def test_recovery_readback_survives_unconfirmed_replacement_cleanup(later_cleanup):
    trial = _report(final_stock=7)
    rows = list(trial.observations)
    cleanup = _events(trial, "worker_exited")[-1]
    if later_cleanup == "missing-exit":
        rows.remove(cleanup)
    else:
        cleanup["details"]["exit_code"] = 1

    result = _verified_trial(_with_observations(trial, rows))
    assert result["status"] == "incomplete"
    assert result["committed_effect"] == "unknown"
    assert result["proof"]["readbacks"]["after_recovery"]["stock"] == 7
    assert "Recovery stock was 7. Expected 9." in result["contradictions"]
    assert any("exit" in gap.lower() for gap in result["gaps"])


def test_missing_protected_return_id_stays_incomplete_with_wrong_stock():
    trial = _report(final_stock=7)
    result = _events(trial, "delivery_result")[-1]["details"]["result"]
    del result["reservation_id"]

    checked = _verified_trial(trial)
    assert checked["status"] == "incomplete"
    assert checked["proof"]["readbacks"]["after_recovery"]["stock"] == 7
    assert "Recovery stock was 7. Expected 9." in checked["contradictions"]
    assert any("record ID" in gap for gap in checked["gaps"])


def test_v2_reports_wrong_protected_return_even_when_stock_differs(tmp_path, capsys):
    reason = "Independent committed results differ from the scenario fixture expectations."
    affected = _report(final_stock=7, status=RunStatus.FAILED, reason=reason)
    replay_result = _events(affected, "delivery_result")[-1]["details"]
    replay_result["result"] = {"status": "reserved", "reservation_id": "wrong-return"}
    reports = [affected if (broker, mode) == ("rabbitmq", ProtectionMode.PROTECTED)
               else _report(broker, mode) for broker, mode in _SLOTS]

    live = _write(tmp_path, reports)
    code, replay = _replay_cli(tmp_path, capsys)
    assert code == 1 and live["status"] == replay["status"] == "failed"
    for comparison in (live, replay):
        slot = comparison["slots"]["rabbitmq"]["protected"]
        assert not slot["gaps"]
        assert "Recovery stock was 7. Expected 9." in slot["contradictions"]
        assert any("different reservation ID" in issue for issue in slot["contradictions"])


@pytest.mark.parametrize(("replacement", "durable", "expected", "secondary"), (
    ({"status": "insufficient_stock"}, "reservation-first", RunStatus.FAILED, "insufficient_stock"),
    ({"status": "reserved", "reservation_id": "reservation-first"}, "wrong-durable-id",
     RunStatus.FAILED, "Recovery durable result"),
    ({"status": "reserved"}, "wrong-durable-id", RunStatus.INCOMPLETE, "Recovery durable result"),
    ({"status": "insufficient_stock"}, None, RunStatus.INCOMPLETE, "insufficient_stock"),
))
def test_v2_preserves_independent_protected_outcomes_with_wrong_stock(
    replacement, durable, expected, secondary, tmp_path, capsys,
):
    reason = "The protected recovery did not verify."
    affected = _report(final_stock=7, status=expected, reason=reason)
    _events(affected, "delivery_result")[-1]["details"]["result"] = replacement
    recovered = _events(affected, "readback_observed")[-1]["details"]["state"]
    observed = {"status": "reserved"}
    if durable is not None:
        observed["reservation_id"] = durable
    recovered["results"] = [{**recovered["results"][0], "result": observed}]
    reports = [affected if (broker, mode) == ("rabbitmq", ProtectionMode.PROTECTED)
               else _report(broker, mode) for broker, mode in _SLOTS]

    live = _write(tmp_path, reports)
    code, replay = _replay_cli(tmp_path, capsys)
    assert code == (2 if expected is RunStatus.INCOMPLETE else 1)
    assert live["status"] == replay["status"] == expected
    for comparison in (live, replay):
        slot = comparison["slots"]["rabbitmq"]["protected"]
        assert slot["status"] == expected
        assert "Recovery stock was 7. Expected 9." in slot["contradictions"]
        assert any(secondary in issue for issue in slot["contradictions"])
        assert bool(slot["gaps"]) == (expected is RunStatus.INCOMPLETE)
        if expected is RunStatus.INCOMPLETE:
            assert any("record ID" in gap for gap in slot["gaps"])


@pytest.mark.parametrize("witness", ("recorded", "legacy", "summary-only"))
def test_v2_late_verification_deadline_preserves_slot_status_and_phase(witness, tmp_path, capsys):
    trials = [_report(broker, mode) for broker, mode in _SLOTS]
    trial = trials[0]
    finish = trial.observations[-1]
    reason = "Deadline expired during verification. Inspect the retained evidence before retrying."
    finish["details"] = {"status": "incomplete", "reason": reason, "phase": "verification"}
    if witness == "recorded":
        finish["details"]["deadline_exceeded"] = True
    elif witness == "legacy":
        finish["elapsed_ms"] = 150_001
    trials[0] = replace(trial, status=RunStatus.INCOMPLETE, reason=reason)

    live = _write(tmp_path, trials)
    code, replay = _replay_cli(tmp_path, capsys)
    identity = trial.spec.mode.value
    live_slot = live["slots"]["rabbitmq"][identity]
    replay_slot = replay["slots"]["rabbitmq"][identity]
    assert code == 2 and live["status"] == replay["status"] == "incomplete"
    if witness == "summary-only":
        assert replay_slot["status"] == "verified"
        assert any("disagrees" in gap for gap in replay["gaps"])
    else:
        assert replay_slot["status"] == live_slot["status"] == "incomplete"
        assert live_slot["incomplete_phase"] == replay_slot["incomplete_phase"] == "verification"
        assert reason in live_slot["gaps"] and reason in replay_slot["gaps"]
        assert not any("disagrees" in gap for gap in replay["gaps"])
        assert replay_slot["proof"]["readbacks"]["after_recovery"]["stock"] in (8, 9)


def test_source_drift_keeps_v2_readbacks_but_prevents_committed_qualification(tmp_path, capsys):
    trials = [_report(broker, mode) for broker, mode in _SLOTS]
    trial = trials[-1]
    reason = evidence.SOURCE_CHANGED
    _events(trial, "run_finished")[0]["details"] = {
        "status": "incomplete", "reason": reason, "phase": "source_identity",
        "source_after": {"revision": "1" * 40, "working_tree": "dirty"},
    }
    trials[-1] = replace(trial, status=RunStatus.INCOMPLETE, reason=reason)
    live = _write(tmp_path, trials)
    _, replay = _replay_cli(tmp_path, capsys)
    assert live["source_scope"] == replay["source_scope"] == "diagnostic"
    assert live["status"] == replay["status"] == "incomplete"
    slot = replay["slots"][trial.spec.transport][trial.spec.mode.value]
    assert slot["status"] == "incomplete" and slot["incomplete_phase"] == "source_identity"
    assert reason in slot["gaps"] and slot["proof"]["readbacks"]["after_recovery"]["stock"] in (8, 9)
    assert replay["slots"]["rabbitmq"]["protected"]["status"] == "verified"


@pytest.mark.parametrize("scenario", ("inventory", "scheduling"))
@pytest.mark.parametrize("change_during", ("fixture", "trial artifact", "rendered report", "staged index"))
def test_v2_source_drift_during_fixture_or_artifact_write_is_diagnostic(
    change_during, tmp_path, monkeypatch, capsys, scenario,
):
    from contextlib import contextmanager
    from types import SimpleNamespace

    from retry_lab import runner

    checkout = Path(__file__).resolve().parents[1]
    changed = {"revision": "d" * 40, "working_tree": "clean"}
    source = _SOURCE
    load_fixture = runner._load_fixture
    write_artifact = evidence._write_artifact
    fsync = os.fsync
    observed_trials = []
    identities = iter(["comparison", *(f"{broker}-{mode.value}" for broker, mode in _SLOTS)])

    @contextmanager
    def session(self, project):
        yield SimpleNamespace(ready=lambda: None)

    def load(*args, **kwargs):
        nonlocal source
        loaded = load_fixture(*args, **kwargs)
        if change_during == "fixture":
            source = changed
        return loaded

    def observe(spec, _root, _lab, *, prepared, comparison_source, **_options):
        observed_trials.append(spec)
        trial = (_scheduling_report(spec.transport, spec.mode) if scenario == "scheduling"
                 else _report(spec.transport, spec.mode, run_id=spec.run_id))
        started = trial.observations[0]["details"]
        started["fixture_sha256"] = sha256(prepared[0]).hexdigest()
        started["source"] = comparison_source
        return trial

    def write(root, name, data):
        nonlocal source
        write_artifact(root, name, data)
        if (change_during == "rendered report" and name == "report.md"
                or change_during == "trial artifact" and name.endswith(".jsonl")):
            source = changed

    def sync_index(descriptor):
        nonlocal source
        fsync(descriptor)
        if change_during == "staged index":
            source = changed

    monkeypatch.setattr(evidence.os, "fsync", sync_index)
    monkeypatch.setattr(runner.LabEnvironment, "comparison", session)
    digest = sha256((checkout / f"scenarios/{scenario}.json").read_bytes()).hexdigest()
    monkeypatch.setattr(runner, "source_identity", lambda _: source)
    monkeypatch.setattr(runner, "committed_inventory_fixture_digest", lambda *_: digest)
    monkeypatch.setattr("retry_lab.trace.committed_fixture_digest", lambda *_: digest)
    monkeypatch.setattr(runner, "_load_fixture", load)
    monkeypatch.setattr(runner, "_observe_run", observe)
    monkeypatch.setattr(runner, "uuid4", lambda: SimpleNamespace(hex=next(identities)))
    monkeypatch.setattr(evidence, "_write_artifact", write)

    target = tmp_path / "export"
    options = {"scenario": scenario} if scenario == "scheduling" else {}
    live = runner.run_broker_comparison("fixture-project", target, root=checkout, **options)
    code, replay = _replay_cli(target, capsys)
    assert code == 2 and live["status"] == replay["status"] == "incomplete"
    assert live["source_scope"] == replay["source_scope"] == "diagnostic"
    assert live["source"] == replay["source"] == _SOURCE
    assert live["source_after"] == replay["source_after"] == changed
    assert evidence.SOURCE_CHANGED in replay["gaps"]
    assert not any("disagrees" in gap for gap in replay["gaps"])
    slot = replay["slots"]["rabbitmq"]["protected"]
    if change_during == "fixture":
        assert not observed_trials
        assert slot["status"] == "unstarted"
    else:
        assert len(observed_trials) == 4
        assert slot["status"] == "verified"
        recovered = slot["proof"]["readbacks"]["after_recovery"]
        if scenario == "scheduling":
            assert len(recovered["appointments"]) == 1 and len(recovered["allocations"]) == 4
        else:
            assert recovered["stock"] == 9


@pytest.mark.parametrize("revision_fixture", ("matches", "different_bytes", "absent"))
def test_v2_checks_loaded_fixture_against_the_recorded_revision(
    revision_fixture, tmp_path, monkeypatch, capsys,
):
    from contextlib import contextmanager
    import subprocess
    from types import SimpleNamespace

    from retry_lab import runner

    checkout = tmp_path / "checkout"
    fixture = checkout / "scenarios" / "inventory.json"
    fixture.parent.mkdir(parents=True)
    baseline = (Path(__file__).resolve().parents[1] / "scenarios/inventory.json").read_bytes()
    canonical = baseline.replace(b'"event-1"', b'"event"').replace(b'"intent-1"', b'"intent"')
    fixture.write_bytes(canonical)
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}

    def git(*args):
        subprocess.run(["git", *args], cwd=checkout, env=env, check=True, capture_output=True)

    git("init", "-q")
    if revision_fixture == "absent":
        (checkout / ".gitignore").write_text("/scenarios/inventory.json\n")
        git("add", ".gitignore")
    else:
        git("add", "scenarios/inventory.json")
    git("-c", "user.name=Fixture Test", "-c", "user.email=fixture@example.test",
        "-c", "core.hooksPath=/dev/null", "commit", "--no-gpg-sign", "-qm", "Record synthetic fixture")
    identity = runner.source_identity(checkout)
    assert identity["working_tree"] == "clean"
    loaded = canonical + b"\n" if revision_fixture == "different_bytes" else canonical
    read_bytes = Path.read_bytes
    trials = []
    identities = iter(["comparison", *(f"{broker}-{mode.value}" for broker, mode in _SLOTS)])

    @contextmanager
    def session(self, project):
        yield SimpleNamespace(ready=lambda: None)

    def observe(spec, _root, _lab, *, prepared, comparison_source, **_options):
        trials.append(spec)
        trial = _report(spec.transport, spec.mode, run_id=spec.run_id)
        started = trial.observations[0]["details"]
        started["fixture_sha256"] = sha256(prepared[0]).hexdigest()
        started["source"] = comparison_source
        return trial

    monkeypatch.setattr(Path, "read_bytes", lambda path: loaded if path == fixture else read_bytes(path))
    monkeypatch.setattr(runner.LabEnvironment, "comparison", session)
    monkeypatch.setattr(runner, "_observe_run", observe)
    monkeypatch.setattr(runner, "uuid4", lambda: SimpleNamespace(hex=next(identities)))

    target = tmp_path / "export"
    live = runner.run_broker_comparison("fixture-project", target, root=checkout)
    code, replay = _replay_cli(target, capsys)
    assert runner.source_identity(checkout) == identity
    assert live["source"] == replay["source"] == identity
    assert live["fixture_sha256"] == sha256(loaded).hexdigest()
    if revision_fixture == "matches":
        assert code == 0 and live["status"] == replay["status"] == "verified"
        assert live["source_scope"] == replay["source_scope"] == "committed"
        assert len(trials) == 4
    else:
        assert code == 2 and live["status"] == replay["status"] == "incomplete"
        assert live["source_scope"] == replay["source_scope"] == "diagnostic"
        assert replay["incomplete_phase"] == "source_identity"
        assert not trials
        for result in (live, replay):
            slot = result["slots"]["rabbitmq"]["protected"]
            assert slot["status"] == "unstarted"
            assert any("fixture" in gap and "revision" in gap for gap in slot["gaps"])
        assert not any("disagrees" in gap for gap in replay["gaps"])


def _scheduling_report(broker="rabbitmq", mode=ProtectionMode.PROTECTED, *, slot="2030-01-15T14:00:00Z"):
    from copy import deepcopy

    base = _report(broker, mode)
    spec = replace(base.spec, scenario="scheduling")
    payload = {"patient_id": "patient-1", "provider_id": "provider-1", "location_id": "location-1",
               "room_id": "room-1", "equipment_id": "equipment-1", "slot_start_utc": slot}
    request = {"event_id": "event", "operation_id": "intent", "operation_type": "book_appointment",
               "payload": payload}
    expected_slot = "2030-01-15T14:00:00Z"
    digest = sha256(Envelope(spec.run_id, "scheduling", **request).to_bytes()).hexdigest()
    appointment = {"appointment_id": f"{spec.run_id}-booking", "operation_id": "intent",
                   "patient_id": payload["patient_id"], "location_id": payload["location_id"],
                   "slot_start_utc": expected_slot}
    allocations = [
        {"appointment_id": appointment["appointment_id"], "resource_kind": resource,
         "resource_id": payload[f"{resource}_id"], "slot_start_utc": expected_slot}
        for resource in ("equipment", "patient", "provider", "room")
    ]
    result = {"status": "booked", "appointment_id": appointment["appointment_id"]}
    rows = deepcopy(base.observations)
    for row in rows:
        row["scenario"] = "scheduling"
        event, details = row["event_type"], row["details"]
        if event == "run_started":
            details.update(seed={}, request=request)
            details["invocation"]["arguments"]["scenario"] = "scheduling"
        elif event == "delivery_received":
            details["body_sha256"] = digest
        elif event == "delivery_result":
            is_conflict = details["worker_id"] == "replacement" and mode == ProtectionMode.NAIVE
            details["result"] = {"status": "resource_conflict"} if is_conflict else result.copy()
        elif event == "readback_observed":
            state = details["state"]
            initial = details["phase"] == "initial"
            state.pop("item_id")
            state.pop("stock")
            del state["reservations"]
            state["appointments"] = [] if initial else [appointment.copy()]
            state["allocations"] = [] if initial else [item.copy() for item in allocations]
            for receipt in state["receipts"]:
                receipt["operation_type"] = "book_appointment"
            for stored in state["results"]:
                stored.update(operation_type="book_appointment", result=result.copy())
    return replace(base, spec=spec, observations=rows)


@pytest.mark.parametrize("broker,mode", _SLOTS)
def test_v2_accepts_the_typed_scheduling_trace(broker, mode):
    report = _scheduling_report(broker, mode)
    evidence.validate_broker_trace(_manifest(report), report.observations)


@pytest.mark.parametrize("substitution", ("manifest", "trace", "invocation", "snapshot", "result"))
def test_v2_refuses_cross_scenario_scheduling_attribution(substitution):
    report = _scheduling_report()
    manifest = _manifest(report)
    rows = report.observations
    if substitution == "manifest":
        manifest["scenario"] = "inventory"
    elif substitution == "trace":
        rows[1]["scenario"] = "inventory"
    elif substitution == "invocation":
        manifest["started"]["invocation"]["arguments"].pop("scenario")
    elif substitution == "snapshot":
        rows[1]["details"]["state"] = _report().observations[1]["details"]["state"]
    else:
        next(row for row in rows if row["event_type"] == "delivery_result")["details"]["result"] = {
            "status": "reserved", "reservation_id": "other"
        }
    with pytest.raises(evidence.EvidenceError):
        evidence.validate_broker_trace(manifest, rows)


def test_v2_writes_and_reads_a_scheduling_matrix(tmp_path):
    index = write_broker_comparison(tmp_path, "comparison", [_scheduling_report(*slot) for slot in _SLOTS],
                                   scenario="scheduling", fixture_sha256=_FIXTURE, source=_SOURCE)
    assert evidence.load_broker_index(tmp_path) == index
    assert index["scenario"] == "scheduling"
    for broker, mode in _SLOTS:
        manifest, rows = evidence.load_broker_trial(tmp_path, index, broker, mode.value)
        assert manifest["scenario"] == "scheduling" and all(row["scenario"] == "scheduling" for row in rows)
    index["scenario"] = "inventory"
    with pytest.raises(evidence.EvidenceError, match="manifest"):
        evidence.load_broker_trial(tmp_path, index, "rabbitmq", "protected")


@pytest.mark.parametrize("broker", ("rabbitmq", "jetstream"))
def test_protected_scheduling_proves_original_commit_and_replay(broker):
    report = _scheduling_report(broker, slot="2030-01-15T09:00:00-05:00")
    checked = verification.verify_broker_trial(_manifest(report), report.observations)
    assert checked["status"] == "verified", checked["gaps"]
    proof = checked["proof"]
    assert proof["readbacks"]["initial"]["appointments"] == []
    assert proof["readbacks"]["at_checkpoint"]["allocations"] == proof["readbacks"]["after_recovery"]["allocations"]
    [original] = proof["readbacks"]["at_checkpoint"]["appointments"]
    assert proof["application_results"][1]["result"] == {"status": "booked", "appointment_id": original["appointment_id"]}
    assert proof["acknowledgment"]["receipt"] == ("confirmed" if broker == "jetstream" else "unknown")


def test_scheduling_retains_proven_contradictions_alongside_a_result_gap():
    report = _scheduling_report()
    rows = report.observations
    recovery = next(row["details"]["state"] for row in rows if row["event_type"] == "readback_observed"
                    and row["details"]["phase"] == "after_recovery")
    recovery["allocations"][0]["resource_id"] = "other-equipment"
    recovery["results"][0]["result"].pop("appointment_id")
    replay = next(row["details"] for row in rows if row["event_type"] == "delivery_result"
                  and row["details"]["worker_id"] == "replacement")
    replay["result"]["appointment_id"] = "another-booking"
    checked = verification.verify_broker_trial(_manifest(report), rows)
    assert checked["status"] == "incomplete" and checked["committed_effect"] == "unknown"
    assert any("record ID" in gap for gap in checked["gaps"])
    assert any("allocation" in issue for issue in checked["contradictions"])
    assert any("different appointment ID" in issue for issue in checked["contradictions"])


def _write_scheduling(root, reports=None, *, unstarted=None):
    return write_broker_comparison(root, "comparison", reports if reports is not None else [
        _scheduling_report(*slot) for slot in _SLOTS
    ], scenario="scheduling", fixture_sha256=_FIXTURE, source=_SOURCE, unstarted=unstarted)


def test_scheduling_matches_canonical_requests_across_all_four_distinct_trials(tmp_path, capsys):
    reports = [_scheduling_report(*slot, slot=(
        "2030-01-15T09:00:00-05:00" if slot[0] == "jetstream" else "2030-01-15T14:00:00Z"
    )) for slot in _SLOTS]
    index = _write_scheduling(tmp_path, reports)
    assert index["status"] == "verified"
    exit_code, offline = _replay_cli(tmp_path, capsys)
    assert exit_code == 0 and offline["status"] == "verified"


@pytest.mark.parametrize("mutation", ("return", "extra-allocation", "receipt", "stored"))
def test_scheduling_naive_control_checks_returns_and_committed_effects_independently(mutation):
    report = _scheduling_report("rabbitmq", ProtectionMode.NAIVE)
    rows = report.observations
    recovered = next(row["details"]["state"] for row in rows if row["event_type"] == "readback_observed"
                     and row["details"]["phase"] == "after_recovery")
    replay = next(row["details"] for row in rows if row["event_type"] == "delivery_result"
                  and row["details"]["worker_id"] == "replacement")
    if mutation == "return":
        replay["result"] = {"status": "booked", "appointment_id": recovered["appointments"][0]["appointment_id"]}
    elif mutation == "extra-allocation":
        recovered["allocations"].append({**recovered["allocations"][0], "resource_id": "extra-resource"})
    elif mutation == "receipt":
        recovered["receipts"].append({"event_id": "event", "operation_id": "intent",
                                      "operation_type": "book_appointment", "logical_consumer_id": "retry-lab"})
    else:
        recovered["results"].append({"operation_id": "intent", "operation_type": "book_appointment",
                                     "result": {"status": "booked", "appointment_id": "some-booking"}})
    checked = verification.verify_broker_trial(_manifest(report), rows)
    assert checked["status"] == "failed" and checked["committed_effect"] == "observed"
    clue = {"return": "resource_conflict", "extra-allocation": "allocation", "receipt": "receipt", "stored": "result"}
    assert any(clue[mutation] in issue for issue in checked["contradictions"])


@pytest.mark.parametrize(("field", "clue"), (("fixture_sha256", "fixture digest"), ("source", "source identity"),
                                            ("fault", "failure boundary"), ("dependencies", "common dependencies")))
def test_scheduling_matrix_refuses_unmatched_trial_metadata(tmp_path, capsys, field, clue):
    reports = [_scheduling_report(*slot) for slot in _SLOTS]
    start = reports[1].observations[0]["details"]
    if field == "dependencies":
        start[field]["python"] = "3.11.12"
    elif field == "source":
        start[field] = {"revision": "c" * 40, "working_tree": "clean"}
    elif field == "fault":
        start[field] = "precommit-preack"
    else:
        start[field] = "d" * 64
    index = _write_scheduling(tmp_path, reports)
    assert index["status"] == "incomplete"
    code, result = _replay_cli(tmp_path, capsys)
    assert code == 2 and any(clue in gap for gap in result["gaps"])


def _scheduling_complete_contradiction():
    synthetic = _scheduling_report("jetstream", ProtectionMode.PROTECTED)
    replay = _events(synthetic, "delivery_result")[1]["details"]
    replay["result"]["appointment_id"] = "unexpected-booking"
    reason = "Synthetic contradiction in the protected scheduling return."
    synthetic.observations[-1]["details"].update(status="failed", reason=reason)
    return replace(synthetic, status=RunStatus.FAILED, reason=reason)


def test_scheduling_complete_evidence_reports_contradiction(tmp_path, capsys):
    synthetic = _scheduling_complete_contradiction()
    live = verification.verify_broker_trial(_manifest(synthetic), synthetic.observations[:-1], live=True)
    assert live["status"] == "failed"
    reports = [synthetic if slot == ("jetstream", ProtectionMode.PROTECTED) else _scheduling_report(*slot)
               for slot in _SLOTS]
    index = _write_scheduling(tmp_path, reports)
    assert index["status"] == "failed"
    code, replay = _replay_cli(tmp_path / "comparison.json", capsys)
    assert code == 1 and replay["status"] == "failed" and replay["view"] == "recorded_replay"
    assert replay["slots"]["jetstream"]["protected"]["contradictions"] == live["contradictions"]
    assert replay["slots"]["rabbitmq"]["protected"]["status"] == "verified"

    (tmp_path / index["slots"]["rabbitmq"]["naive"]["trace"]["path"]).write_text("{}\n")
    code, incomplete = _replay_cli(tmp_path, capsys)
    assert code == 2 and incomplete["status"] == "incomplete"
    assert incomplete["slots"]["rabbitmq"]["naive"]["committed_effect"] == "unknown"
    assert incomplete["slots"]["jetstream"]["protected"]["contradictions"] == live["contradictions"]


def test_scheduling_replay_exposes_source_bound_input_and_readbacks(tmp_path, capsys):
    index = _write_scheduling(tmp_path)
    code, replay = _replay_cli(tmp_path, capsys)
    assert code == 0 and replay["fixture_sha256"] == index["fixture_sha256"]
    assert replay["fault"] == "postcommit-preack"
    proof = replay["slots"]["jetstream"]["protected"]["proof"]
    assert proof["request"]["canonical_intent"]["payload"]["slot_start_utc"] == "2030-01-15T14:00:00Z"
    assert proof["request"]["published"]["operation_type"] == "book_appointment"
    report_text = (tmp_path / index["report"]["path"]).read_text()
    assert "postcommit-preack" in report_text and "provider-1" in report_text
    assert "jetstream-protected-booking" in report_text


@pytest.mark.parametrize("change", ("omitted-results", "altered-summary", "substituted-manifest"))
def test_scheduling_replay_rejects_changed_summaries_and_artifacts(tmp_path, capsys, change):
    index = _write_scheduling(tmp_path)
    root = tmp_path
    if change == "omitted-results":
        report_path = root / index["report"]["path"]
        report_path.write_text("".join(line for line in report_path.read_text().splitlines(keepends=True)
                                     if not line.startswith("- Application result")))
        index["report"]["sha256"] = sha256(report_path.read_bytes()).hexdigest()
    elif change == "altered-summary":
        index["slots"]["rabbitmq"]["naive"]["gaps"] = ["Unsupported verdict claim."]
    else:
        old_slot = index["slots"]["rabbitmq"]["naive"]
        different = index["slots"]["rabbitmq"]["protected"]
        source = (root / different["manifest"]["path"]).read_bytes()
        (root / old_slot["manifest"]["path"]).write_bytes(source)
        old_slot["manifest"]["sha256"] = sha256(source).hexdigest()
    _json(root / "comparison.json", index)
    code, replay = _replay_cli(root, capsys)
    assert code == 2 and replay["status"] == "incomplete"
    assert replay["slots"]["jetstream"]["protected"]["status"] == "verified"


@pytest.mark.parametrize(("broker", "omitted", "gap"), [
    ("rabbitmq", "ack_attempted", "replacement acknowledgment attempt"),
    ("jetstream", "ack_attempted", "replacement acknowledgment attempt"),
    ("jetstream", "delivery_result", "replacement application result"),
    ("jetstream", "commit_observed", "replacement outer commit"),
    ("rabbitmq", "checkpoint_observed", "postcommit checkpoint"),
    ("rabbitmq", "checkpoint_readback", "checkpoint readback"),
    ("rabbitmq", None, None),
])
def test_scheduling_recovery_readback_outlives_missing_trial_observations(tmp_path, capsys, broker, omitted, gap):
    report = _scheduling_report(broker)
    recovered = next(
        row["details"]["state"] for row in _events(report, "readback_observed")
        if row["details"]["phase"] == "after_recovery"
    )
    recovered["allocations"][0]["resource_id"] = "different-synthetic-equipment"

    def keep(row):
        event, details = row["event_type"], row["details"]
        if omitted == "checkpoint_observed":
            return event != omitted
        if omitted == "checkpoint_readback":
            return event != "readback_observed" or details["phase"] != "at_checkpoint"
        return event != omitted or details.get("worker_id") != "replacement"

    expected = RunStatus.INCOMPLETE if omitted else RunStatus.FAILED
    reason = f"Missing {gap}." if gap else "Observed a different equipment allocation."
    report = _with_observations(replace(report, status=expected, reason=reason),
                                [row for row in report.observations if keep(row)])
    report.observations[-1]["details"].update(status=expected.value, reason=reason)

    live = verification.verify_broker_trial(_manifest(report), report.observations[:-1], live=True)
    assert live["status"] == expected.value
    if gap:
        assert any(gap in issue for issue in live["gaps"])
    assert len(live["proof"]["deliveries"]) == 2
    assert live["proof"]["readbacks"]["after_recovery"]["allocations"] == recovered["allocations"]
    assert any("allocation" in issue for issue in live["contradictions"])
    assert live["committed_effect"] == ("unknown" if gap else "observed")
    if omitted == "ack_attempted":
        ack = live["proof"]["acknowledgment"]
        if broker == "jetstream":
            assert ack["attempt_seq"] is None and ack["receipt"] == "confirmed"
        else:
            assert ack is None

    reports = [
        report if slot == (broker, ProtectionMode.PROTECTED) else _scheduling_report(*slot) for slot in _SLOTS
    ]
    index = _write_scheduling(tmp_path, reports)
    assert index["status"] == expected.value
    exit_code, replay = _replay_cli(tmp_path, capsys)
    assert exit_code == (2 if gap else 1)
    assert replay["status"] == expected.value
    assert replay["slots"][broker]["protected"]["proof"] == live["proof"]
    assert replay["slots"][broker]["protected"]["contradictions"] == live["contradictions"]
    if gap:
        assert any(gap in issue for issue in replay["slots"][broker]["protected"]["gaps"])
        assert replay["committed_effect"] == "unknown"


@pytest.mark.parametrize(("problem", "excluded", "diagnostic"), [
    ("missing summary field", {("rabbitmq", "naive")}, "invalid fields"),
    ("non-object summary", {("rabbitmq", "naive")}, "invalid fields"),
    ("duplicate run ID", {("rabbitmq", "naive"), ("jetstream", "naive")}, "reuse a run ID"),
    ("duplicate destination", {("rabbitmq", "naive"), ("rabbitmq", "protected")}, "reuse a run ID"),
    ("malformed duplicate destination", {("rabbitmq", "naive"), ("rabbitmq", "protected")}, "reuse a run ID"),
])
def test_scheduling_replay_isolates_invalid_slot_index_entries(tmp_path, capsys, problem, excluded, diagnostic):
    reports = [
        _scheduling_complete_contradiction() if slot == ("jetstream", ProtectionMode.PROTECTED)
        else _scheduling_report(*slot) for slot in _SLOTS
    ]
    index = _write_scheduling(tmp_path, reports)
    assert index["status"] == "failed"
    naive = index["slots"]["rabbitmq"]["naive"]
    if problem == "duplicate run ID":
        naive["run_id"] = index["slots"]["jetstream"]["naive"]["run_id"]
    if "duplicate destination" in problem:
        naive["destination"] = index["slots"]["rabbitmq"]["protected"]["destination"].copy()
    if problem in ("missing summary field", "malformed duplicate destination"):
        del naive["gaps"]
    if problem == "non-object summary":
        index["slots"]["rabbitmq"]["naive"] = None
    _json(tmp_path / "comparison.json", index)

    exit_code, replay = _replay_cli(tmp_path, capsys)
    assert exit_code == 2 and replay["status"] == "incomplete"
    assert replay["source_scope"] == "diagnostic" and replay["committed_effect"] == "unknown"
    assert len(replay["slots"]) == 2
    for broker, mode in evidence.SLOTS:
        slot = replay["slots"][broker][mode]
        if (broker, mode) in excluded:
            assert slot["status"] == "incomplete" and slot["committed_effect"] == "unknown"
            assert slot["run_id"] is None and slot["trace"] is None and slot["manifest"] is None
            assert not slot["proof"]["readbacks"]
        else:
            assert slot["status"] == ("failed" if (broker, mode) == ("jetstream", "protected") else "verified")
            assert slot["proof"]["readbacks"]["after_recovery"]["appointments"]
    assert any(diagnostic in gap for gap in replay["gaps"])
    assert any("different appointment ID" in item for item in replay["contradictions"])


@pytest.mark.parametrize("problem", ("invalid identity", "incomplete matrix"))
def test_scheduling_replay_refuses_comparison_wide_index_errors(tmp_path, capsys, problem):
    index = _write_scheduling(tmp_path)
    if problem == "invalid identity":
        index["comparison_id"] = None
    else:
        del index["slots"]["rabbitmq"]["naive"]
    _json(tmp_path / "comparison.json", index)
    code, replay = _replay_cli(tmp_path, capsys)
    assert code == 2 and replay["status"] == "incomplete" and replay["slots"] == {}
    assert any("comparison index is unavailable" in item for item in replay["gaps"])

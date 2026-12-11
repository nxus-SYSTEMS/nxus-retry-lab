"""Reproduce the inventory crash against two owned brokers and inspect its evidence."""

from contextlib import suppress
import json
import os
from selectors import DefaultSelector, EVENT_READ
import signal
import subprocess
import sys
from time import monotonic
from uuid import uuid4

from retry_lab.comparison_evidence import load_broker_index, load_broker_trial
from retry_lab.contracts import ProtectionMode, RunReport, RunSpec, RunStatus

from conftest import ROOT


def test_protected_pair_retains_the_original_committed_result(comparison_lab):
    from retry_lab.runner import _observe_run

    comparison_id = uuid4().hex
    run_ids = set()
    for broker in ("rabbitmq", "jetstream"):
        spec = RunSpec(comparison_lab.project, uuid4().hex, "inventory", ProtectionMode.PROTECTED,
                       transport=broker, comparison_id=comparison_id)
        report = _observe_run(spec, ROOT, comparison_lab, broker_comparison=True)
        assert report.status is RunStatus.VERIFIED, (broker, report.reason)
        assert spec.run_id not in run_ids
        run_ids.add(spec.run_id)
        _check_trial(spec, report)


def test_full_cli_comparison_retains_four_independently_verified_trials(cli_comparison_project, tmp_path):
    output = tmp_path / "complete"
    command = [sys.executable, "-m", "retry_lab", "compare-brokers",
               "--project", cli_comparison_project, "--output", str(output)]
    started = monotonic()
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, start_new_session=True) as process:
        try:
            with DefaultSelector() as selector:
                selector.register(process.stderr, EVENT_READ)
                progress = process.stderr.readline() if selector.select(timeout=15) else ""
            feedback_ms = (monotonic() - started) * 1000
            still_running = process.poll() is None
            stdout, stderr = process.communicate(timeout=4 * (150 + 60 + 5) + 60)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise
    assert process.returncode == 0, progress + stderr
    assert still_running and "compar" in progress.lower(), progress
    print(f"compare-brokers first useful stderr: {feedback_ms:.1f} ms")

    result = json.loads(stdout)
    index = load_broker_index(output)
    assert index == result
    assert index["schema_version"] == 2 and index["scenario"] == "inventory"
    assert index["status"] == "verified"
    assert set(index["slots"]) == {"rabbitmq", "jetstream"}

    run_ids, scopes = set(), set()
    effects = {}
    for broker, slots in index["slots"].items():
        assert set(slots) == {"naive", "protected"}
        effects[broker] = {}
        for mode, slot in slots.items():
            assert slot["status"] == "verified", (broker, mode, slot)
            assert slot["manifest"]["path"] == f"trials/{broker}/{mode}.manifest.json"
            assert slot["trace"]["path"] == f"trials/{broker}/{mode}.jsonl"
            manifest, rows = load_broker_trial(output, index, broker, mode)
            spec = RunSpec(cli_comparison_project, slot["run_id"], "inventory", ProtectionMode(mode),
                           transport=broker, comparison_id=index["comparison_id"])
            assert slot["destination"] == spec.broker_destination
            assert spec.run_id not in run_ids
            run_ids.add(spec.run_id)
            scopes.add(tuple(sorted(slot["destination"].items())))
            report = RunReport(spec, RunStatus.VERIFIED, tuple(rows), tuple(manifest["readback_refs"]))
            effects[broker][mode] = _check_trial(spec, report)
    assert len(run_ids) == len(scopes) == 4
    assert effects["rabbitmq"] == effects["jetstream"] == {"naive": (9, 8, 2), "protected": (9, 9, 1)}


def _check_trial(spec, report):
    def events(kind):
        return [row for row in report.observations if row["event_type"] == kind]

    assert all(row["schema_version"] == 2 and row["broker"] == spec.transport
               and row["mode"] == spec.mode.value and row["run_id"] == spec.run_id
               and row["comparison_id"] == spec.comparison_id for row in report.observations)
    [initial, at_checkpoint, recovered] = events("readback_observed")
    expected_phases = ("initial", "at_checkpoint", "after_recovery")
    assert tuple(row["details"]["phase"] for row in (initial, at_checkpoint, recovered)) == expected_phases
    assert all(row["details"]["provenance"] == "independent_postgresql"
               and row["details"]["namespace"] == spec.run_id
               for row in (initial, at_checkpoint, recovered))
    assert list(report.readback_refs) == [initial["seq"], at_checkpoint["seq"], recovered["seq"]]

    [attempt] = events("publish_attempted")
    [accepted] = events("publish_confirmed")
    [first, replacement] = events("delivery_received")
    [first_commit, replay_commit] = events("commit_observed")
    [checkpoint] = events("checkpoint_observed")
    [forced, clean_exit] = events("worker_exited")
    [original_result, replay_result] = events("delivery_result")
    [ack] = events("ack_attempted")
    [first_ready, replacement_ready] = events("worker_ready")

    order = (initial, attempt, accepted, first, first_commit, original_result, checkpoint, at_checkpoint,
             forced, replacement_ready, replacement, replay_commit, replay_result, ack, recovered, clean_exit)
    assert all(earlier["seq"] < later["seq"] for earlier, later in zip(order, order[1:]))
    assert first_ready["seq"] < first["seq"]
    assert checkpoint["details"]["name"] == "postcommit-preack"
    assert first_commit["details"]["boundary"] == replay_commit["details"]["boundary"] == "outer_transaction"
    assert forced["details"]["forced"] is True and forced["details"]["exit_code"] == -signal.SIGKILL
    assert clean_exit["details"]["forced"] is False and clean_exit["details"]["exit_code"] == 0

    first_info, next_info = first["details"], replacement["details"]
    first_worker, next_worker = first_info["worker_id"], next_info["worker_id"]
    assert first_worker != next_worker
    assert first_worker == first_ready["details"]["worker_id"] == forced["details"]["worker_id"]
    assert next_worker == replacement_ready["details"]["worker_id"] == clean_exit["details"]["worker_id"]
    assert next_worker == ack["details"]["worker_id"]
    for identity in ("event_id", "operation_id"):
        assert first_info[identity] == next_info[identity] == attempt["details"][identity] == accepted["details"][identity]
    assert first_info["body_sha256"] == next_info["body_sha256"]
    assert len(first_info["body_sha256"]) == 64
    first_native, next_native = first_info["native"], next_info["native"]
    [ack_receipt] = events("ack_receipt")
    assert ack["seq"] < ack_receipt["seq"] < recovered["seq"]
    for key in ("worker_id", "event_id", "operation_id"):
        assert ack_receipt["details"][key] == ack["details"][key]
    receipt_status = ack_receipt["details"]["broker_receipt"]
    publication = accepted["details"]["native"]
    assert ack["details"].get("broker_receipt", "unknown") == "unknown"
    if spec.transport == "rabbitmq":
        assert publication["routed"] is True
        assert not first_native["redelivered"] and next_native["redelivered"]
        assert receipt_status == "unknown"
    else:
        assert (first_native["delivery_count"], next_native["delivery_count"]) == (1, 2)
        assert next_native["consumer_sequence"] > first_native["consumer_sequence"]
        for identity in ("stream", "consumer"):
            assert first_native[identity] == next_native[identity] == spec.broker_destination[identity]
        assert first_native["stream_sequence"] == next_native["stream_sequence"] == publication["stream_sequence"] > 0
        assert publication["stream"] == spec.broker_destination["stream"]
        assert publication.get("duplicate", False) is False
        assert receipt_status in ("unknown", "confirmed")

    before, parked, after = (row["details"]["state"] for row in (initial, at_checkpoint, recovered))
    assert before["item_id"] == "stock" and before["stock"] == 10
    assert all(before[key] == [] for key in ("reservations", "receipts", "results", "conflicts"))
    assert parked["stock"] == 9
    [reservation] = parked["reservations"]
    original_id = reservation["reservation_id"]
    assert reservation in after["reservations"]
    assert all({key: row[key] for key in ("item_id", "quantity", "operation_id")} == {
        "item_id": "stock", "quantity": 1, "operation_id": first_info["operation_id"],
    } for row in after["reservations"])
    assert after["conflicts"] == parked["conflicts"] == []
    assert original_result["details"]["disposition"] == "applied"
    original = {"status": "reserved", "reservation_id": original_id}
    assert original_result["details"]["result"] == original

    if spec.mode == ProtectionMode.PROTECTED:
        assert after["stock"] == 9 and after["reservations"] == parked["reservations"]
        [receipt] = parked["receipts"]
        [result] = parked["results"]
        assert receipt["event_id"] == first_info["event_id"]
        assert receipt["operation_id"] == result["operation_id"] == first_info["operation_id"]
        assert after["receipts"] == parked["receipts"] and after["results"] == parked["results"]
        assert replay_result["details"]["disposition"] == "replayed"
        assert replay_result["details"]["result"] == result["result"] == original
    else:
        assert after["stock"] == 8 and len(after["reservations"]) == 2
        [additional_id] = [row["reservation_id"] for row in after["reservations"]
                           if row["reservation_id"] != original_id]
        assert all(state[key] == [] for state in (parked, after) for key in ("receipts", "results"))
        assert replay_result["details"]["disposition"] == "applied"
        assert replay_result["details"]["result"] == {"status": "reserved", "reservation_id": additional_id}
    return parked["stock"], after["stock"], len(after["reservations"])

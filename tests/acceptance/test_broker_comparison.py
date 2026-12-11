"""The protected crash proof must follow a real delivery on both brokers."""

import signal
from uuid import uuid4

from retry_lab.contracts import ProtectionMode, RunSpec, RunStatus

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


def _check_trial(spec, report):
    def events(kind):
        return [row for row in report.observations if row["event_type"] == kind]

    assert all(row["schema_version"] == 2 and row["broker"] == spec.transport
               and row["mode"] == "protected" and row["run_id"] == spec.run_id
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
    assert parked["stock"] == after["stock"] == 9
    [reservation] = parked["reservations"]
    assert after["reservations"] == parked["reservations"]
    assert {key: reservation[key] for key in ("item_id", "quantity", "operation_id")} == {
        "item_id": "stock", "quantity": 1, "operation_id": first_info["operation_id"],
    }
    [receipt] = parked["receipts"]
    [result] = parked["results"]
    assert receipt["event_id"] == first_info["event_id"]
    assert receipt["operation_id"] == result["operation_id"] == first_info["operation_id"]
    assert after["receipts"] == parked["receipts"] and after["results"] == parked["results"]
    assert after["conflicts"] == parked["conflicts"] == []
    expected = {"status": "reserved", "reservation_id": reservation["reservation_id"]}
    assert original_result["details"]["disposition"] == "applied"
    assert replay_result["details"]["disposition"] == "replayed"
    assert original_result["details"]["result"] == replay_result["details"]["result"] == result["result"] == expected

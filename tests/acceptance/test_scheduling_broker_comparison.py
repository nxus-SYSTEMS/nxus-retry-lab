"""Qualify the same scheduling booking across both owned local brokers."""

from uuid import uuid4

from retry_lab.contracts import ProtectionMode, RunSpec, RunStatus
from retry_lab.report import verify_broker_trial
from retry_lab.runner import _observe_run

from conftest import ROOT


def _observed(rows, event):
    return [row["details"] for row in rows if row["event_type"] == event]


def _assert_booking_trial(rows, mode):
    initial, checkpoint, recovered = _observed(rows, "readback_observed")
    assert [item["phase"] for item in (initial, checkpoint, recovered)] == [
        "initial", "at_checkpoint", "after_recovery"
    ]
    assert all(item["provenance"] == "independent_postgresql" for item in (initial, checkpoint, recovered))
    assert all(value == [] for value in initial["state"].values())
    [appointment] = checkpoint["state"]["appointments"]
    assert recovered["state"]["appointments"] == [appointment]
    assert recovered["state"]["allocations"] == checkpoint["state"]["allocations"]
    assert appointment["slot_start_utc"] == "2030-01-15T14:00:00Z"
    assert {row["resource_kind"]: row["resource_id"] for row in recovered["state"]["allocations"]} == {
        "patient": "patient-1", "provider": "provider-1", "room": "room-1", "equipment": "equipment-1",
    }
    assert len(recovered["state"]["allocations"]) == 4
    assert all(row["appointment_id"] == appointment["appointment_id"] for row in recovered["state"]["allocations"])
    result = _observed(rows, "delivery_result")[-1]
    expected = ({"status": "booked", "appointment_id": appointment["appointment_id"]}
                if mode is ProtectionMode.PROTECTED else {"status": "resource_conflict"})
    assert result["result"] == expected
    [attempt] = _observed(rows, "ack_attempted")
    assert attempt["worker_id"] == result["worker_id"]
    [published] = _observed(rows, "publish_confirmed")
    first, replay = _observed(rows, "delivery_received")
    assert first["event_id"] == replay["event_id"] == published["event_id"]
    assert first["operation_id"] == replay["operation_id"] == published["operation_id"]
    assert first["body_sha256"] == replay["body_sha256"]


def test_scheduling_protected_pair_preserves_each_original_booking(comparison_lab):
    comparison_id = uuid4().hex
    destinations = set()
    for broker in ("rabbitmq", "jetstream"):
        spec = RunSpec(comparison_lab.project, uuid4().hex, "scheduling", ProtectionMode.PROTECTED,
                       transport=broker, comparison_id=comparison_id)
        run = _observe_run(spec, ROOT, comparison_lab, broker_comparison=True)
        assert run.status == RunStatus.VERIFIED, (broker, run.reason)
        manifest = {"schema_version": 2, "comparison_id": comparison_id, "run_id": spec.run_id,
                    "scenario": spec.scenario, "broker": broker, "mode": spec.mode.value,
                    "destination": spec.broker_destination, "started": run.observations[0]["details"],
                    "readback_refs": list(run.readback_refs), "status": run.status.value, "reason": run.reason}
        checked = verify_broker_trial(manifest, run.observations)
        assert checked["status"] == "verified", checked["gaps"]
        _assert_booking_trial(run.observations, spec.mode)
        assert spec.destination not in destinations
        destinations.add(spec.destination)

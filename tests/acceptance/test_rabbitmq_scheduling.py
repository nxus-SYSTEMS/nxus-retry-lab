"""Live scheduling cases use the same worker and store as inventory."""
import importlib
import json
from pathlib import Path
from uuid import uuid4

import pytest

from retry_lab.contracts import ContractError, Envelope, ProtectionMode, RunSpec
from test_rabbitmq_inventory import ROOT, _InventoryHarness, _record


FIXTURE = json.loads((ROOT / "scenarios/scheduling.json").read_text())
ORIGINAL = FIXTURE["requests"][0]["payload"]
SLOT = ORIGINAL["slot_start_utc"]
ADJACENT = FIXTURE["cases"]["adjacent_start_utc"]


def _booking(run_id, event, operation, **changes):
    return Envelope(run_id, "scheduling", event, operation, "book_appointment",
                    {**ORIGINAL, **changes})


def test_a07_replay_uses_shared_crash_harness(lab, tmp_path):
    from retry_lab.runner import run_comparison

    output = tmp_path / "scheduling"
    index = run_comparison(lab.project, "scheduling", output, root=ROOT)
    assert index["status"] == "verified", index["reasons"]
    assert set(index["legs"]) == {"naive", "protected"}
    for mode, leg in index["legs"].items():
        rows = [json.loads(line) for line in (output / leg["trace"]["path"]).read_text().splitlines()]
        deliveries = [e["details"] for e in rows if e["event_type"] == "delivery_received"]
        assert len(deliveries) == 2 and not deliveries[0]["redelivered"] and deliveries[1]["redelivered"]
        for field in ("event_id", "operation_id", "body_sha256"):
            assert deliveries[0][field] == deliveries[1][field]
        assert sum(e["event_type"] == "publish_confirmed" for e in rows) == 1
        checkpoints = [e for e in rows if e["event_type"] == "checkpoint_observed"]
        assert len(checkpoints) == 1 and checkpoints[0]["details"]["name"] == "postcommit-preack"
        assert any(e["event_type"] == "worker_exited" and e["details"]["forced"] for e in rows)
        before, after = [e["details"]["state"] for e in rows if e["event_type"] == "readback_observed"]
        assert before["appointments"] == after["appointments"]
        assert before["allocations"] == after["allocations"]
        assert len(after["appointments"]) == 1 and len(after["allocations"]) == 4
        results = [e["details"] for e in rows if e["event_type"] == "delivery_result"]
        if mode == "protected":
            assert results[0]["result"] == results[1]["result"]
            assert results[1]["result"]["appointment_id"] == after["appointments"][0]["appointment_id"]
        else:
            assert results[1]["result"]["status"] == "resource_conflict"


class _SchedulingHarness(_InventoryHarness):
    def seed(self):
        self.store.initialize(self.spec.run_id, self.spec.scenario, {}, mode=self.spec.mode)

    def publish_booking(self, event, operation, **changes):
        import asyncio
        from retry_lab.runner import _publish

        envelope = _booking(self.spec.run_id, event, operation, **changes)
        result = asyncio.run(_publish(self.lab, self.queue, envelope, uuid4().hex, 10))
        assert result.status == "confirmed"

    def consume_booking(self, label, *, terminal=False):
        worker = self.worker(label)
        self.expect(worker, "delivery_received")
        result = self.result(worker, terminal=terminal)
        self.finish(worker)
        return result


@pytest.mark.parametrize("mode", list(ProtectionMode))
@pytest.mark.parametrize("shared", (*FIXTURE["cases"]["shared_resources"], "cross_location", "adjacent"))
def test_a08_distinct_bookings_respect_capacity(lab, mode, shared):
    harness = _SchedulingHarness(lab, RunSpec(lab.project, uuid4().hex, "scheduling", mode))
    try:
        harness.seed()
        alternative = {name: "other-" + value for name, value in ORIGINAL.items() if name.endswith("_id")}
        if shared == "cross_location":
            alternative["provider_id"] = ORIGINAL["provider_id"]
            alternative["location_id"] = FIXTURE["cases"]["alternate_location"]
        elif shared == "adjacent":
            alternative = {"slot_start_utc": ADJACENT}
        else:
            alternative[shared] = ORIGINAL[shared]
        harness.publish_booking("event-1", "booking-1")
        harness.publish_booking("event-2", "booking-2", **alternative)
        workers = [harness.worker("booking-1", fault="race"), harness.worker("booking-2", fault="race")]
        delivered = [harness.expect(worker, "delivery_received") for worker in workers]
        assert len({row["operation_id"] for row in delivered}) == 2
        gates = [harness.expect(worker, "race_ready") for worker in workers]
        assert len({row["worker_id"] for row in gates}) == 2
        for worker in workers:
            worker.release()
        outcomes = [harness.result(worker)["result"] for worker in workers]
        for worker in workers:
            harness.finish(worker)
        state = harness.state()
        expected_count = 2 if shared == "adjacent" else 1
        assert len(state["appointments"]) == expected_count
        assert len(state["allocations"]) == 4 * expected_count
        winners = {appointment["appointment_id"] for appointment in state["appointments"]}
        requests = {"booking-1": ORIGINAL, "booking-2": {**ORIGINAL, **alternative}}
        expected_allocations = set()
        for appointment in state["appointments"]:
            payload = requests[appointment["operation_id"]]
            for field in ("location_id", "patient_id", "slot_start_utc"):
                assert appointment[field] == payload[field]
            expected_allocations.update(
                (appointment["appointment_id"], kind, payload[f"{kind}_id"], payload["slot_start_utc"])
                for kind in ("patient", "provider", "room", "equipment")
            )
        assert {(row["appointment_id"], row["resource_kind"], row["resource_id"], row["slot_start_utc"])
                for row in state["allocations"]} == expected_allocations
        if shared != "adjacent":
            [loser] = [outcome for outcome in outcomes if outcome["status"] == "resource_conflict"]
            [winner] = [outcome for outcome in outcomes if outcome["status"] != "resource_conflict"]
            assert winner["appointment_id"] in winners and "appointment_id" not in loser
        else:
            assert {outcome["appointment_id"] for outcome in outcomes} == winners
        _record(f"a08-{mode.value}-{shared}", {"run_id": harness.spec.run_id, "gates": gates,
                                             "outcomes": outcomes, "state": state})
    finally:
        harness.close()


def test_a09_reused_intent_for_available_slot_is_terminal(lab):
    harness = _SchedulingHarness(lab, RunSpec(lab.project, uuid4().hex, "scheduling", ProtectionMode.PROTECTED))
    try:
        harness.seed()
        harness.publish_booking("event-original", "intent")
        original = harness.consume_booking("original")
        assert "appointment_id" in original["result"]
        before = harness.state()
        assert {item["slot_start_utc"] for item in before["allocations"]} == {SLOT}
        harness.publish_booking("event-changed", "intent", slot_start_utc=ADJACENT)
        conflict = harness.consume_booking("changed", terminal=True)
        assert conflict["result"]["status"] == "identity_conflict"
        assert conflict["result"]["kind"] == "operation"
        after = harness.state()
        for key in ("appointments", "allocations", "results", "receipts"):
            assert before[key] == after[key]
        assert after["conflicts"][0]["diagnostic_id"] == conflict["result"]["diagnostic_id"]
        _record("a09", {"conflict": conflict, "before": before, "after": after})
    finally:
        harness.close()


@pytest.mark.parametrize("start", ("2030-01-15T14:00:00", "2030-01-15T14:01:00Z"))
def test_booking_slot_must_be_aligned_and_include_offset(start):
    scheduling = importlib.import_module("retry_lab.scenarios.scheduling")
    with pytest.raises(ContractError, match="slot"):
        scheduling.validate(_booking("trial", "event", "intent", slot_start_utc=start))


@pytest.mark.parametrize("mode", list(ProtectionMode))
@pytest.mark.parametrize("start", ("2030-01-15T14:00:00", "2030-01-15T14:01:00Z"))
def test_invalid_booking_leaves_the_run_without_effects(lab, mode, start):
    from retry_lab.store import Store

    store = Store(lab.db_dsn)
    run_id = uuid4().hex
    store.initialize(run_id, "scheduling", {}, mode=mode)
    before = store.readback(run_id, "scheduling")
    with pytest.raises(ContractError, match="slot"):
        store.apply_delivery(_booking(run_id, "event", "intent", slot_start_utc=start), mode)
    assert store.readback(run_id, "scheduling") == before
    assert not any(before[key] for key in ("appointments", "allocations", "receipts", "results", "conflicts"))


def test_booking_offsets_normalize_to_the_same_utc_slot():
    scheduling = importlib.import_module("retry_lab.scenarios.scheduling")
    canonical = _booking("trial", "event-a", "intent")
    offset = _booking("trial", "event-b", "intent", slot_start_utc="2030-01-15T15:00:00+01:00")
    assert scheduling.validate(canonical)["slot_start_utc"] == scheduling.validate(offset)["slot_start_utc"] == SLOT
    assert canonical.operation_semantics() == offset.operation_semantics()
    assert b"+01:00" in offset.to_bytes()

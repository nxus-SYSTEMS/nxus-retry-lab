"""A01 and A02 require a real RabbitMQ redelivery and PostgreSQL readback."""
import hashlib
import importlib
import json
import signal
from pathlib import Path

import pytest

from retry_lab.contracts import ContractError, Envelope, ProtectionMode


ROOT = Path(__file__).resolve().parents[2]


def test_live_inventory_comparison(lab, tmp_path):
    runner = importlib.import_module("retry_lab.runner")
    destination = tmp_path / "proof"
    result = runner.run_comparison(lab.project, "inventory", destination, root=ROOT)
    assert result["status"] == "verified", result
    index = json.loads((destination / "comparison.json").read_text())
    assert index == result
    assert (destination / "report.md").is_file()
    assert set(index["legs"]) == {"naive", "protected"}
    runs_of = {}
    for mode in ("naive", "protected"):
        leg = index["legs"][mode]
        for key in ("trace", "manifest"):
            artifact = leg[key]
            saved = (destination / artifact["path"]).read_bytes()
            assert hashlib.sha256(saved).hexdigest() == artifact["sha256"]
        runs_of[mode] = [
            json.loads(row) for row in (destination / leg["trace"]["path"]).read_text().splitlines()
        ]

    assert runs_of["naive"][0]["details"]["fixture_sha256"] == runs_of["protected"][0]["details"]["fixture_sha256"]
    assert runs_of["naive"][0]["run_id"] != runs_of["protected"][0]["run_id"]
    for mode, events in runs_of.items():
        def kind(name):
            return [e for e in events if e["event_type"] == name]

        assert len(kind("publish_attempted")) == len(kind("publish_confirmed")) == 1
        first, replacement = kind("delivery_received")
        assert not first["details"]["redelivered"]
        assert replacement["details"]["redelivered"]
        for identity in ("event_id", "operation_id", "body_sha256"):
            assert first["details"][identity] == replacement["details"][identity]
        assert first["details"]["worker_id"] != replacement["details"]["worker_id"]
        checkpoint, = kind("checkpoint_observed")
        killed = next(exit_row for exit_row in kind("worker_exited") if exit_row["details"]["forced"])
        assert killed["details"]["exit_code"] != 0
        assert first["seq"] < checkpoint["seq"] < killed["seq"] < replacement["seq"]
        assert not any(row["seq"] < killed["seq"] for row in kind("ack_attempted"))
        before, after = [row["details"] for row in kind("readback_observed")]
        assert before["phase"] == "at_checkpoint"
        assert after["phase"] == "after_recovery"
        assert before["provenance"] == after["provenance"] == "independent_postgresql"
        assert before["state"]["stock"] == 9
        [original] = before["state"]["reservations"]
        if mode == "naive":
            assert after["state"]["stock"] == 8
            assert len({row["reservation_id"] for row in after["state"]["reservations"]}) == 2
        else:
            assert after["state"]["stock"] == 9
            assert after["state"]["reservations"] == [original]
            assert len(after["state"]["receipts"]) == 1
            assert len(after["state"]["results"]) == 1
            results = kind("delivery_result")
            assert results[-1]["details"]["result"]["reservation_id"] == original["reservation_id"]
            assert results[-1]["details"]["disposition"] == "replayed"


@pytest.mark.parametrize("quantity", (0, -1, True, 1.25, "1"))
def test_inventory_quantity_is_rejected_before_mutation(quantity):
    inventory = importlib.import_module("retry_lab.scenarios.inventory")
    envelope = Envelope("case", "inventory", "event", "intent", "reserve_inventory",
                        {"item_id": "stock", "quantity": quantity})
    with pytest.raises(ContractError, match="quantity"):
        inventory.validate(envelope)


def test_apply_delivery_reuses_its_durable_result(lab):
    store_module = importlib.import_module("retry_lab.store")
    import uuid
    run_id = uuid.uuid4().hex
    envelope = Envelope(run_id, "inventory", "event", "intent",
                        "reserve_inventory", {"item_id": "stock", "quantity": 1})
    store = store_module.Store(lab.db_dsn)
    store.initialize(run_id, "inventory", {"item_id": "stock", "stock": 10}, mode=ProtectionMode.PROTECTED)
    first = store.apply_delivery(envelope, ProtectionMode.PROTECTED)
    replay = store.apply_delivery(envelope, ProtectionMode.PROTECTED)
    assert first.result == replay.result
    assert replay.disposition == "replayed"
    state = store.readback(run_id, "inventory")
    assert state["stock"] == 9
    assert len(state["reservations"]) == len(state["results"]) == len(state["receipts"]) == 1

@pytest.mark.parametrize("mode", list(ProtectionMode))
@pytest.mark.parametrize("quantity", [0, 1.25])
def test_invalid_inventory_delivery_leaves_the_seed_unchanged(lab, mode, quantity):
    from uuid import uuid4
    from retry_lab.store import Store

    store = Store(lab.db_dsn)
    run_id = uuid4().hex
    store.initialize(run_id, "inventory", {"item_id": "stock", "stock": 10}, mode=mode)
    before = store.readback(run_id, "inventory")
    envelope = Envelope(run_id, "inventory", "event", "intent", "reserve_inventory",
                        {"item_id": "stock", "quantity": quantity})
    with pytest.raises(ContractError, match="positive integer"):
        store.apply_delivery(envelope, mode)
    assert store.readback(run_id, "inventory") == before
    assert before["stock"] == 10
    assert not any(before[key] for key in ("reservations", "receipts", "results", "conflicts"))


def _record(case, facts):
    import os
    output = os.environ.get("RETRY_LAB_IDENTITY_DIR")
    if output:
        directory = Path(output)
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / f"{case}.json").open("x") as stream:
            json.dump(facts, stream, indent=2, sort_keys=True)


def _protected(lab):
    from uuid import uuid4
    from retry_lab.contracts import RunSpec

    return RunSpec(lab.project, uuid4().hex, "inventory", ProtectionMode.PROTECTED)


class _InventoryHarness:
    def __init__(self, lab, spec):
        from retry_lab.store import Store
        from retry_lab.trace import Trace
        self.lab, self.spec = lab, spec
        self.queue = f"retry-lab-{spec.run_id}"
        self.store = Store(lab.db_dsn)
        self.trace = Trace(spec)
        self.workers = []

    def seed(self):
        self.store.initialize(self.spec.run_id, "inventory", {"item_id": "stock", "stock": 10},
                              mode=self.spec.mode)

    def publish(self, event, operation, quantity=1):
        import asyncio
        from uuid import uuid4
        from retry_lab.runner import _publish

        envelope = Envelope(self.spec.run_id, "inventory", event, operation,
                            "reserve_inventory", {"item_id": "stock", "quantity": quantity})
        confirmed = asyncio.run(_publish(self.lab, self.queue, envelope, uuid4().hex, 10))
        assert confirmed.status == "confirmed"

    def worker(self, label, **options):
        from retry_lab.runner import Worker
        worker = Worker(self.lab, self.spec, self.queue, label, **options)
        self.workers.append(worker)
        worker.expect(self.trace, "worker_ready", 15)
        return worker

    def finish(self, worker):
        worker.finish(self.trace, force=False, wait=5)

    def close(self):
        for worker in self.workers:
            if not worker.closed:
                worker.finish(self.trace, force=True, wait=5)

    def expect(self, worker, which):
        return worker.expect(self.trace, which, 15)

    def result(self, worker, terminal=False):
        self.expect(worker, "commit_observed")
        result = self.expect(worker, "delivery_result")
        self.expect(worker, "terminal_reject_attempted" if terminal else "ack_attempted")
        return result

    def state(self):
        return self.store.readback(self.spec.run_id, self.spec.scenario)


def test_a03_new_intent_after_protected_crash_recovery(lab):
    from retry_lab.runner import run_scenario
    spec = _protected(lab)
    recovered = run_scenario(spec, root=ROOT)
    assert recovered.status == "verified", recovered.reason
    harness = _InventoryHarness(lab, spec)
    try:
        before = harness.state()
        harness.publish("fresh-event", "fresh-intent")
        worker = harness.worker("fresh-worker")
        harness.expect(worker, "delivery_received")
        assert harness.result(worker)["disposition"] == "applied"
        harness.finish(worker)
        after = harness.state()
        assert before["stock"] == 9 and after["stock"] == 8
        assert len({row["reservation_id"] for row in after["reservations"]}) == 2
        _record("a03", {"before": before, "after": after})
    finally:
        harness.close()


@pytest.mark.parametrize("kind", ("event", "operation"))
def test_a04_conflict_is_terminal_and_worker_accepts_followup(lab, kind):
    harness = _InventoryHarness(lab, _protected(lab))
    try:
        harness.seed()
        harness.publish("event-1", "intent-1")
        original = harness.worker("original")
        harness.expect(original, "delivery_received")
        harness.result(original)
        harness.finish(original)
        before = harness.state()

        event_id, operation_id = ("event-1", "fresh-intent") if kind == "event" else ("fresh-event", "intent-1")
        harness.publish(event_id, operation_id, 2)
        continuing = harness.worker("continuing", deliveries=2)
        harness.expect(continuing, "delivery_received")
        rejected = harness.result(continuing, terminal=True)
        assert rejected["result"]["status"] == "identity_conflict"
        assert rejected["result"]["kind"] == kind
        assert rejected["disposition"] == "terminal_reject"
        unchanged = harness.state()
        for key in ("stock", "reservations", "receipts", "results"):
            assert unchanged[key] == before[key], key
        assert len(unchanged["conflicts"]) == 1
        assert unchanged["conflicts"][0]["kind"] == kind
        assert unchanged["conflicts"][0]["diagnostic_id"] == rejected["result"]["diagnostic_id"]

        harness.publish("valid-follow-up", "valid-follow-up")
        delivery = harness.expect(continuing, "delivery_received")
        assert delivery["event_id"] == "valid-follow-up"
        assert harness.result(continuing)["disposition"] == "applied"
        harness.finish(continuing)
        assert harness.state()["stock"] == 8
        _record(f"a04-{kind}", {"rejected": rejected, "after_conflict": unchanged, "after_followup": harness.state()})
    finally:
        harness.close()


def test_a05_rollback_is_seen_after_exit_before_restart(lab):
    from dataclasses import replace
    from retry_lab.runner import run_scenario

    report = run_scenario(replace(_protected(lab), fault="precommit"), root=ROOT)
    assert report.status == "verified", report.reason
    events = report.observations
    checkpoint, = [row for row in events if row["event_type"] == "checkpoint_observed"]
    assert checkpoint["details"]["preceding"] == "writes_staged"
    before, after = [row for row in events if row["event_type"] == "readback_observed"]
    assert before["details"]["phase"] == "after_exit_before_restart"
    [forced] = [row for row in events if row["event_type"] == "worker_exited" and row["details"]["forced"]]
    [replacement] = [row for row in events if row["event_type"] == "worker_ready"
                     and row["details"]["worker_id"] != forced["details"]["worker_id"]]
    assert forced["details"]["exit_code"] == -signal.SIGKILL
    assert checkpoint["seq"] < forced["seq"] < before["seq"] < replacement["seq"]
    before_state, after_state = before["details"]["state"], after["details"]["state"]
    assert before_state["stock"] == 10
    assert not any(before_state[key] for key in ("receipts", "results", "reservations"))
    assert after_state["stock"] == 9
    assert all(len(after_state[key]) == 1 for key in ("receipts", "results", "reservations"))
    delivered = [row for row in events if row["event_type"] == "delivery_received"]
    assert len(delivered) == 2 and delivered[1]["details"]["redelivered"]
    assert delivered[1]["details"]["worker_id"] == replacement["details"]["worker_id"]
    for field in ("event_id", "operation_id", "body_sha256"):
        assert delivered[0]["details"][field] == delivered[1]["details"][field]
    assert sum(row["event_type"] == "publish_attempted" for row in events) == 1
    _record("a05", {"observations": list(events)})


def test_a06_two_workers_race_on_one_operation(lab):
    harness = _InventoryHarness(lab, _protected(lab))
    try:
        harness.seed()
        harness.publish("event-first", "one-intent")
        harness.publish("event-second", "one-intent")
        first = harness.worker("contestant-1", fault="race")
        second = harness.worker("contestant-2", fault="race")
        deliveries = [harness.expect(worker, "delivery_received") for worker in (first, second)]
        assert len({entry["event_id"] for entry in deliveries}) == 2
        gates = [harness.expect(worker, "race_ready") for worker in (first, second)]
        assert len({entry["worker_id"] for entry in gates}) == 2
        first.release()
        second.release()
        outcomes = [harness.result(worker) for worker in (first, second)]
        for worker in (first, second):
            harness.finish(worker)
        assert outcomes[0]["result"] == outcomes[1]["result"]
        assert {result["disposition"] for result in outcomes} == {"applied", "replayed"}
        state = harness.state()
        assert state["stock"] == 9
        assert len(state["reservations"]) == len(state["results"]) == 1
        assert len(state["receipts"]) == 2
        assert {receipt["operation_id"] for receipt in state["receipts"]} == {"one-intent"}
        _record("a06", {"arrival_gate": gates, "outcomes": outcomes, "state": state})
    finally:
        harness.close()

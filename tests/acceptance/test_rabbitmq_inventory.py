"""A01 and A02 require a real RabbitMQ redelivery and PostgreSQL readback."""
import hashlib
import importlib
import json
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
    store.initialize(run_id, "inventory", {"item_id": "stock", "stock": 10})
    first = store.apply_delivery(envelope, ProtectionMode.PROTECTED)
    replay = store.apply_delivery(envelope, ProtectionMode.PROTECTED)
    assert first.result == replay.result
    assert replay.disposition == "replayed"
    state = store.readback(run_id, "inventory")
    assert state["stock"] == 9
    assert len(state["reservations"]) == len(state["results"]) == len(state["receipts"]) == 1

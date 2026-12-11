"""Check inventory comparison identities and the independent starting state."""

from hashlib import sha256

import pytest

from retry_lab import contracts


def test_fresh_destinations_leave_the_original_envelope_unchanged():
    specs = [
        contracts.RunSpec("proof", "run-rabbit", "inventory", contracts.ProtectionMode.PROTECTED),
        contracts.RunSpec(
            "proof", "run-jetstream", "inventory", contracts.ProtectionMode.NAIVE,
            transport="jetstream",
        ),
    ]
    envelopes = [
        contracts.Envelope(
            spec.run_id, "inventory", "event-1", "intent-1", "reserve_inventory",
            {"item_id": "stock", "quantity": 1},
        )
        for spec in specs
    ]

    assert specs[0].destination == "retry-lab-run-rabbit"
    assert specs[1].destination == "retry-lab-run-jetstream"
    assert specs[0].broker_destination == {"queue": "retry-lab-run-rabbit"}
    assert specs[1].broker_destination == {
        "subject": "retry-lab-run-jetstream", "stream": "retry-lab-run-jetstream",
        "consumer": "retry-lab-worker",
    }
    assert all(row.schema_version == 1 for row in envelopes)
    assert len({sha256(row.to_bytes()).hexdigest() for row in envelopes}) == 2
    assert envelopes[0].operation_semantics() == envelopes[1].operation_semantics()


@pytest.mark.parametrize("changes", [
    {"stock": None}, {"stock": 9}, {"stock": True}, {"item_id": "other"},
    {"reservations": [{"reservation_id": "original"}]}, {"receipts": [{}]}, {"results": [{}]},
    {"conflicts": [{}]},
])
def test_initial_inventory_requires_the_actual_fresh_snapshot(changes):
    seed = {"item_id": "stock", "stock": 10}
    snapshot = {**seed, "reservations": [], "receipts": [], "results": [], "conflicts": []}
    assert contracts.matches_inventory_seed(snapshot, seed)
    assert not contracts.matches_inventory_seed({**snapshot, **changes}, seed)

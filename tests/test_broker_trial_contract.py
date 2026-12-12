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


@pytest.mark.parametrize("broker", ("rabbitmq", "jetstream"))
@pytest.mark.parametrize("mode", tuple(contracts.ProtectionMode))
def test_scheduling_comparison_uses_the_same_fixed_slot_and_distinct_native_targets(broker, mode):
    from pathlib import Path
    from retry_lab.runner import _load_fixture

    root = Path(__file__).resolve().parents[1]
    spec = contracts.RunSpec("proof", f"{broker}-{mode.value}", "scheduling", mode,
                             transport=broker, comparison_id="comparison")
    data, seed, envelope = _load_fixture(root, spec, broker_comparison=True)
    assert seed == {}
    assert data == (root / "scenarios/scheduling.json").read_bytes()
    assert envelope.schema_version == 1 and envelope.operation_type == "book_appointment"
    assert envelope.operation_semantics()["payload"]["slot_start_utc"] == "2030-01-15T14:00:00Z"
    assert set(envelope.payload) == {"patient_id", "provider_id", "location_id", "room_id",
                                     "equipment_id", "slot_start_utc"}
    assert set(spec.broker_destination.values()) >= {f"retry-lab-{broker}-{mode.value}"}
    if broker == "jetstream":
        with pytest.raises(contracts.ContractError, match="transport"):
            _load_fixture(root, spec)
    invalid = contracts.RunSpec("proof", "invalid", "scheduling", mode, fault="precommit",
                                transport=broker, comparison_id="comparison")
    with pytest.raises(contracts.ContractError, match="fault"):
        _load_fixture(root, invalid, broker_comparison=True)


def test_scheduling_comparison_rejects_a_nonempty_seed(tmp_path):
    import json
    from pathlib import Path
    from retry_lab.runner import _load_fixture

    root = Path(__file__).resolve().parents[1]
    fixture = json.loads((root / "scenarios/scheduling.json").read_bytes())
    fixture["seed"] = {"unexpected": True}
    changed = tmp_path / "scheduling.json"
    changed.write_text(json.dumps(fixture))
    spec = contracts.RunSpec("proof", "trial", "scheduling", contracts.ProtectionMode.PROTECTED, fixture=changed)
    with pytest.raises(contracts.ContractError, match="fixture"):
        _load_fixture(root, spec, broker_comparison=True)


def test_legacy_protected_inventory_retains_the_precommit_selector():
    from pathlib import Path
    from retry_lab.runner import _load_fixture

    root = Path(__file__).resolve().parents[1]
    spec = contracts.RunSpec("proof", "legacy-precommit", "inventory", contracts.ProtectionMode.PROTECTED,
                             fault="precommit")
    _, seed, envelope = _load_fixture(root, spec)
    assert seed["stock"] == 10 and envelope.operation_type == "reserve_inventory"
    with pytest.raises(contracts.ContractError, match="fault"):
        _load_fixture(root, spec, broker_comparison=True)

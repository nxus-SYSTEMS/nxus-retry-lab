import json
import unittest
from dataclasses import FrozenInstanceError

from retry_lab.contracts import (
    ContractError,
    Delivery,
    DeliveryMetadata,
    Disposition,
    Envelope,
    Outcome,
    ProtectionMode,
    RunReport,
    RunSpec,
    RunStatus,
)


INVENTORY = {
    "schema_version": 1,
    "run_id": "run-01",
    "scenario": "inventory",
    "event_id": "event-01",
    "operation_id": "intent-01",
    "operation_type": "reserve_inventory",
    "payload": {"item_id": "sku-01", "quantity": 1},
}

SCHEDULING = {
    **INVENTORY,
    "scenario": "scheduling",
    "operation_type": "book_appointment",
    "payload": {
        "provider_id": "provider-01",
        "patient_id": "patient-01",
        "location_id": "location-01",
        "room_id": "room-01",
        "equipment_id": "equipment-01",
        "slot_start_utc": "2030-01-01T10:00:00Z",
    },
}


def wire(fields=INVENTORY, **changes):
    return json.dumps({**fields, **changes}).encode("utf-8")


class EnvelopeTests(unittest.TestCase):
    def test_round_trip_keeps_ids_and_canonical_wire(self):
        decoded = Envelope.from_bytes(
            wire(), expected_run="run-01", expected_scenario="inventory"
        )
        self.assertEqual((decoded.event_id, decoded.operation_id), ("event-01", "intent-01"))
        self.assertEqual(
            decoded.to_bytes(),
            b'{"event_id":"event-01","operation_id":"intent-01","operation_type":'
            b'"reserve_inventory","payload":{"item_id":"sku-01","quantity":1},'
            b'"run_id":"run-01","scenario":"inventory","schema_version":1}',
        )
        self.assertEqual(decoded, Envelope.from_bytes(decoded.to_bytes()))

    def test_new_event_can_carry_the_same_operation(self):
        first = Envelope.from_bytes(wire())
        second = Envelope.from_bytes(wire(event_id="event-02"))
        self.assertNotEqual(first.event_id, second.event_id)
        self.assertEqual(first.operation_id, second.operation_id)
        self.assertNotEqual(first.to_bytes(), second.to_bytes())

    def test_scheduling_envelope_uses_the_same_boundary(self):
        decoded = Envelope.from_bytes(wire(SCHEDULING), expected_scenario="scheduling")
        self.assertEqual(decoded.operation_type, "book_appointment")
        self.assertEqual(decoded.payload["equipment_id"], "equipment-01")

    def test_envelope_copies_its_payload_and_freezes_identity(self):
        payload = dict(INVENTORY["payload"])
        message = Envelope("run-01", "inventory", "event-01", "intent-01",
                           "reserve_inventory", payload)
        payload["quantity"] = 99
        self.assertEqual(message.payload["quantity"], 1)
        with self.assertRaises(TypeError):
            message.payload["quantity"] = 2
        for field in ("event_id", "operation_id"):
            with self.subTest(field=field), self.assertRaises(FrozenInstanceError):
                setattr(message, field, "another-id")

    def test_mismatched_run_or_scenario_is_rejected(self):
        for context in ({"expected_run": "run-02"}, {"expected_scenario": "scheduling"}):
            with self.subTest(context=context), self.assertRaises(ContractError):
                Envelope.from_bytes(wire(), **context)

    def test_unadmitted_version_and_pairing_are_rejected(self):
        cases = (
            {"schema_version": 2},
            {"schema_version": True},
            {"schema_version": 1.0},
            {"scenario": "other"},
            {"operation_type": "book_appointment"},
            {"operation_type": "unknown"},
        )
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ContractError):
                Envelope.from_bytes(wire(**changes))
        with self.assertRaises(ContractError):
            Envelope.from_bytes(wire(SCHEDULING, operation_type="reserve_inventory"))

    def test_invalid_identifiers_are_rejected_by_both_entry_points(self):
        cases = (
            ("run_id", "../foreign"),
            ("event_id", ""),
            ("event_id", "a" * 65),
            ("event_id", 1),
            ("operation_id", "op:2"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                with self.assertRaises(ContractError):
                    Envelope.from_bytes(wire(**{field: value}))
                with self.assertRaises(ContractError):
                    Envelope(**{**INVENTORY, field: value})

    def test_missing_unknown_duplicate_and_malformed_json_are_rejected(self):
        without_event = {name: value for name, value in INVENTORY.items() if name != "event_id"}
        cases = (
            wire(without_event),
            wire(redelivered=True),
            wire().replace(b'"run_id":', b'"run_id":"run-02","run_id":', 1),
            wire().replace(b'"item_id":', b'"item_id":"wrong","item_id":', 1),
            wire().replace(b'"quantity": 1', b'"quantity": NaN', 1),
            b"null",
            b'{"run_id":',
            b"\xff",
        )
        for raw in cases:
            with self.subTest(raw=raw), self.assertRaises(ContractError):
                Envelope.from_bytes(raw)

    def test_scenario_specific_payload_shape_and_ids_are_checked(self):
        for payload in ([], {"item_id": "sku-01"}, {"item_id": "..", "quantity": 1},
                        {"item_id": "sku-01", "quantity": 1, "receive_count": 4}):
            with self.subTest(payload=payload), self.assertRaises(ContractError):
                Envelope.from_bytes(wire(payload=payload))
        wrong_type = {**SCHEDULING["payload"], "location_id": 5}
        with self.assertRaises(ContractError):
            Envelope.from_bytes(wire(SCHEDULING, payload=wrong_type))


class OutcomeTests(unittest.TestCase):
    def test_replay_can_reuse_the_result_with_its_own_delivery_disposition(self):
        result = {"reservation_id": "reservation-01", "details": {"units": [1]}}
        applied = Outcome(result, Disposition.APPLIED)
        replayed = Outcome(result, Disposition.REPLAYED)
        body = wire()
        first = Delivery(body, DeliveryMetadata(delivery_tag=1, redelivered=False))
        second = Delivery(body, DeliveryMetadata(delivery_tag=2, redelivered=True))

        result["details"]["units"].append(2)
        self.assertEqual(applied.result, replayed.result)
        self.assertEqual(replayed.result["details"]["units"], (1,))
        self.assertEqual(replayed.disposition, Disposition.REPLAYED)
        self.assertNotEqual(applied.disposition, replayed.disposition)
        self.assertEqual(first.body, second.body)
        self.assertFalse(first.metadata.redelivered)
        self.assertTrue(second.metadata.redelivered)
        with self.assertRaises(TypeError):
            replayed.result["details"]["units"] = (2,)

    def test_report_keeps_unverified_result_and_readback_reference_distinct(self):
        spec = RunSpec("retry-lab", "run-01", "inventory", ProtectionMode.NAIVE)
        report = RunReport(
            spec, RunStatus.INCOMPLETE,
            observations=({"seq": 3, "event_type": "readback_observed"},),
            readback_refs=(3,),
            reason="checkpoint observation missing",
        )
        self.assertEqual(report.spec.fault, "postcommit-preack")
        self.assertEqual(report.status, RunStatus.INCOMPLETE)
        self.assertEqual(report.readback_refs, (3,))
        self.assertEqual(report.observations[0]["event_type"], "readback_observed")
        self.assertEqual(report.reason, "checkpoint observation missing")


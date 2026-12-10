import json
import unittest
from dataclasses import replace

from retry_lab.contracts import Delivery, DeliveryMetadata, Envelope


class OperationIdentityTests(unittest.TestCase):
    def setUp(self):
        self.envelope = Envelope(
            "run-1", "inventory", "event-1", "intent-1",
            "reserve_inventory", {"item_id": "stock", "quantity": 1},
        )

    def test_fresh_event_keeps_operation_intent(self):
        fresh_event = replace(self.envelope, event_id="event-2")
        self.assertNotEqual(self.envelope.to_bytes(), fresh_event.to_bytes())
        expected = {
            "operation_type": "reserve_inventory",
            "operation_id": "intent-1",
            "payload": {"item_id": "stock", "quantity": 1},
        }
        self.assertEqual(self.envelope.operation_semantics(), expected)
        self.assertEqual(fresh_event.operation_semantics(), expected)

    def test_new_intent_or_changed_business_inputs_have_different_semantics(self):
        for change in (
            {"operation_id": "intent-2"},
            {"payload": {"item_id": "stock", "quantity": 2}},
            {"payload": {"item_id": "another-item", "quantity": 1}},
        ):
            with self.subTest(change=change):
                changed = replace(self.envelope, **change)
                self.assertNotEqual(self.envelope.operation_semantics(), changed.operation_semantics())

    def test_delivery_context_and_wire_format_do_not_change_operation_intent(self):
        body = self.envelope.to_bytes()
        first = {
            "delivery": Delivery(body, DeliveryMetadata(1, False)),
            "display_label": "Reserve one unit",
            "receive_count": 1,
            "observed_at_utc": "2030-01-01T10:00:00Z",
        }
        later = {
            "delivery": Delivery(json.dumps(json.loads(body), indent=2).encode(), DeliveryMetadata(9, True)),
            "display_label": "Replay one reservation",
            "receive_count": 2,
            "observed_at_utc": "2030-01-01T10:00:01Z",
        }
        first_envelope = Envelope.from_bytes(first["delivery"].body)
        later_envelope = Envelope.from_bytes(later["delivery"].body)
        self.assertEqual(first_envelope.operation_semantics(), later_envelope.operation_semantics())

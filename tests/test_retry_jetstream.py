import asyncio
import importlib.util
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from retry_lab.contracts import Envelope, PublishStatus


URL = "nats://127.0.0.1:4222"
STREAM = "retry-lab-run-a"
CONSUMER = "retry-lab-worker"
ENVELOPE = Envelope(
    run_id="run-a",
    scenario="inventory",
    event_id="event-a",
    operation_id="intent-a",
    operation_type="reserve_inventory",
    payload={"item_id": "sku-a", "quantity": 1},
)


class OptionalImportTests(unittest.TestCase):
    def test_adapter_module_imports_without_nats(self):
        result = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.modules['nats'] = None; import retry_lab.transports.jetstream"],
            text=True,
            capture_output=True,
            check=False,
            timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipUnless(importlib.util.find_spec("nats"), "requires the broker-comparison extra")
class JetStreamTransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from nats.aio.msg import Msg
        from nats.js import api, errors

        self.Msg = Msg
        self.api = api
        self.errors = errors
        self.wire_client = SimpleNamespace(request=AsyncMock(return_value=Msg(None)))
        self.info = api.ConsumerInfo(
            name=CONSUMER,
            stream_name=STREAM,
            config=api.ConsumerConfig(
                name=CONSUMER, durable_name=CONSUMER,
                ack_policy=api.AckPolicy.EXPLICIT, ack_wait=30, max_deliver=3,
                max_ack_pending=1, filter_subject=STREAM,
            ),
            created=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
        self.subscription = SimpleNamespace(fetch=AsyncMock())
        self.context = SimpleNamespace(
            stream_info=AsyncMock(side_effect=errors.NotFoundError()),
            add_stream=AsyncMock(),
            add_consumer=AsyncMock(return_value=self.info),
            consumer_info=AsyncMock(return_value=self.info),
            pull_subscribe_bind=AsyncMock(return_value=self.subscription),
            publish=AsyncMock(return_value=api.PubAck(stream=STREAM, seq=21)),
        )
        self.connection = SimpleNamespace(
            jetstream=lambda **_: self.context, close=AsyncMock(),
        )
        self.connect = self.enterContext(patch(
            "nats.connect", new_callable=AsyncMock, return_value=self.connection,
        ))

    def transport(self):
        from retry_lab.transports.jetstream import JetStreamTransport

        return JetStreamTransport(URL, STREAM)

    def incoming(self, *, stream=STREAM, consumer=CONSUMER, stream_seq=21,
                 consumer_seq=1, delivery_count=1, subject=STREAM):
        reply = (
            f"$JS.ACK.{stream}.{consumer}.{delivery_count}."
            f"{stream_seq}.{consumer_seq}.1700000000000000000.0"
        )
        return self.Msg(self.wire_client, subject=subject, reply=reply, data=ENVELOPE.to_bytes())

    async def test_prepares_owned_topology_before_exactly_one_publish(self):
        async def accept(subject, payload, *, stream, timeout, headers):
            self.context.add_consumer.assert_awaited_once()
            self.assertEqual((subject, stream, payload, timeout),
                             (STREAM, STREAM, ENVELOPE.to_bytes(), 0.25))
            self.assertEqual(headers["Nats-Msg-Id"], "event-a")
            return self.api.PubAck(stream=STREAM, seq=21, duplicate=False)

        self.context.publish.side_effect = accept
        async with self.transport() as transport:
            await transport.prepare()
            receipt = await transport.publish(ENVELOPE, attempt_id="attempt-a", timeout=0.25)

        self.context.publish.assert_awaited_once()
        self.assertEqual((receipt.attempt_id, receipt.destination, receipt.status),
                         ("attempt-a", STREAM, PublishStatus.CONFIRMED))
        self.assertEqual(receipt.native, {"stream": STREAM, "stream_sequence": 21, "duplicate": False})
        stream = self.context.add_stream.await_args.kwargs["config"]
        self.assertEqual((stream.name, stream.subjects, stream.storage, stream.no_ack),
                         (STREAM, [STREAM], self.api.StorageType.FILE, False))
        consumer = self.context.add_consumer.await_args.kwargs["config"]
        self.assertEqual((consumer.name, consumer.durable_name, consumer.filter_subject),
                         (CONSUMER, CONSUMER, STREAM))
        self.assertEqual((consumer.ack_policy, consumer.ack_wait, consumer.max_deliver,
                          consumer.max_ack_pending, consumer.deliver_subject, consumer.backoff),
                         (self.api.AckPolicy.EXPLICIT, 30, 3, 1, None, None))
        self.assertFalse(self.connect.await_args.kwargs["allow_reconnect"])
        self.connection.close.assert_awaited_once()

    async def test_accepts_omitted_duplicate_status(self):
        async with self.transport() as transport:
            await transport.prepare()
            receipt = await transport.publish(ENVELOPE)

        self.assertIs(receipt.status, PublishStatus.CONFIRMED)
        self.assertEqual(receipt.native, {"stream": STREAM, "stream_sequence": 21})

    async def test_rejects_duplicate_or_mismatched_positive_pubacks(self):
        cases = (
            self.api.PubAck(stream=STREAM, seq=21, duplicate=True),
            self.api.PubAck(stream="different-stream", seq=21),
            self.api.PubAck(stream=STREAM, seq=0),
        )
        async with self.transport() as transport:
            await transport.prepare()
            for response in cases:
                with self.subTest(response=response):
                    self.context.publish.return_value = response
                    receipt = await transport.publish(ENVELOPE)
                    self.assertIsNot(receipt.status, PublishStatus.CONFIRMED)

        self.assertEqual(self.context.publish.await_count, len(cases))

    async def test_rejected_and_uncertain_wire_publishes_are_never_retried(self):
        from nats.errors import TimeoutError as NatsTimeout

        cases = (
            (self.errors.BadRequestError(code=400), PublishStatus.NACKED),
            (self.errors.NoStreamResponseError(), PublishStatus.RETURNED),
            (NatsTimeout(), PublishStatus.UNKNOWN),
        )
        async with self.transport() as transport:
            await transport.prepare()
            for error, wanted_status in cases:
                with self.subTest(error=type(error).__name__):
                    self.context.publish.side_effect = error
                    receipt = await transport.publish(ENVELOPE)
                    self.assertIs(receipt.status, wanted_status)

        self.assertEqual(self.context.publish.await_count, len(cases))

    async def test_worker_replacement_binds_existing_consumer_and_preserves_stream_sequence(self):
        async with self.transport() as first:
            await first.start_consumer()
            self.subscription.fetch.return_value = [self.incoming(consumer_seq=12)]
            original = await first.receive(timeout=5)
        self.wire_client.request.assert_not_awaited()
        async with self.transport() as replacement:
            await replacement.start_consumer()
            self.subscription.fetch.return_value = [self.incoming(consumer_seq=14, delivery_count=2)]
            redelivery = await replacement.receive(timeout=40)

        self.assertEqual(self.context.consumer_info.await_count, 2)
        for bound in self.context.pull_subscribe_bind.await_args_list:
            self.assertEqual(bound.kwargs, {"consumer": CONSUMER, "stream": STREAM})
        self.context.add_stream.assert_not_awaited()
        self.context.add_consumer.assert_not_awaited()
        self.assertEqual([call.kwargs for call in self.subscription.fetch.await_args_list],
                         [{"batch": 1, "timeout": 5}, {"batch": 1, "timeout": 40}])
        for delivery, tag, count in ((original, 12, 1), (redelivery, 14, 2)):
            self.assertEqual(delivery.body, ENVELOPE.to_bytes())
            self.assertEqual((delivery.metadata.delivery_tag, delivery.metadata.redelivered),
                             (tag, count > 1))
            self.assertEqual(delivery.metadata.native, {
                "stream": STREAM, "consumer": CONSUMER, "stream_sequence": 21,
                "consumer_sequence": tag, "delivery_count": count,
            })

    async def test_missing_or_changed_durable_consumer_cannot_be_recreated_by_worker(self):
        for error in (self.errors.NotFoundError(), None):
            with self.subTest(error=error):
                self.context.consumer_info.side_effect = error
                self.info.config.durable_name = "other-consumer"
                async with self.transport() as transport:
                    with self.assertRaises(RuntimeError):
                        await transport.start_consumer()

        self.context.pull_subscribe_bind.assert_not_awaited()
        self.context.add_stream.assert_not_awaited()
        self.context.add_consumer.assert_not_awaited()

    async def test_rejects_invalid_delivery_coordinates(self):
        async with self.transport() as transport:
            await transport.start_consumer()
            for override in ({"consumer": "other"}, {"stream": "other"}, {"subject": "other"},
                             {"stream_seq": 0}, {"consumer_seq": 0}, {"delivery_count": 0}):
                with self.subTest(override=override):
                    self.subscription.fetch.return_value = [self.incoming(**override)]
                    with self.assertRaises(RuntimeError):
                        await transport.receive()

    async def test_retains_unexpected_positive_sequence_and_third_delivery_for_verifier(self):
        async with self.transport() as transport:
            await transport.start_consumer()
            self.subscription.fetch.return_value = [
                self.incoming(stream_seq=57, consumer_seq=16, delivery_count=3),
            ]
            item = await transport.receive()

        self.assertEqual(item.metadata.native["stream_sequence"], 57)
        self.assertEqual(item.metadata.native["delivery_count"], 3)

    async def test_ack_attempt_hook_precedes_wire_request_and_server_confirms(self):
        attempted = []

        async def acknowledge(subject, *, timeout):
            self.assertEqual(attempted, ["started"])
            self.assertEqual((subject, timeout), (message.reply, 0.25))
            return self.Msg(self.wire_client)

        message = self.incoming(delivery_count=2)
        self.subscription.fetch.return_value = [message]
        self.wire_client.request.side_effect = acknowledge
        async with self.transport() as transport:
            await transport.start_consumer()
            delivery = await transport.receive()
            result = await transport.ack(delivery, on_attempt=lambda: attempted.append("started"), timeout=0.25)

        self.assertEqual(result, "confirmed")
        self.wire_client.request.assert_awaited_once()

    async def test_ack_timeout_keeps_attempt_and_leaves_confirmation_unknown(self):
        from nats.errors import TimeoutError as NatsTimeout

        attempted = []
        self.subscription.fetch.return_value = [self.incoming(delivery_count=2)]
        self.wire_client.request.side_effect = NatsTimeout()
        async with self.transport() as transport:
            await transport.start_consumer()
            delivery = await transport.receive()
            result = await transport.ack(delivery, on_attempt=lambda: attempted.append("started"))

        self.assertEqual((result, attempted), ("unknown", ["started"]))
        self.wire_client.request.assert_awaited_once()

    async def test_ack_cancelled_before_client_call_does_not_record_attempt(self):
        attempted = []
        self.subscription.fetch.return_value = [self.incoming()]
        async with self.transport() as transport:
            await transport.start_consumer()
            delivery = await transport.receive()
            task = asyncio.create_task(transport.ack(delivery, on_attempt=lambda: attempted.append("started")))
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        self.assertEqual(attempted, [])
        self.wire_client.request.assert_not_awaited()

    async def test_prepare_refuses_to_reuse_an_existing_trial_stream(self):
        self.context.stream_info.side_effect = None
        async with self.transport() as transport:
            with self.assertRaises(RuntimeError):
                await transport.prepare()

        self.context.add_stream.assert_not_awaited()
        self.context.add_consumer.assert_not_awaited()

    async def test_reject_terminates_the_outstanding_delivery_without_acknowledging_it(self):
        self.wire_client.publish = AsyncMock()
        message = self.incoming()
        self.subscription.fetch.return_value = [message]
        async with self.transport() as transport:
            await transport.start_consumer()
            delivery = await transport.receive()
            await transport.reject(delivery)
            with self.assertRaises(ValueError):
                await transport.ack(delivery)

        self.wire_client.publish.assert_awaited_once_with(message.reply, b"+TERM")
        self.wire_client.request.assert_not_awaited()

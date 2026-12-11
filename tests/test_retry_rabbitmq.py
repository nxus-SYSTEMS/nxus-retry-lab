import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aio_pika import DeliveryMode, IncomingMessage
from aio_pika.exceptions import ChannelInvalidStateError, DeliveryError, PublishError
from aiormq.abc import DeliveredMessage
from pamqp import commands
from pamqp.header import ContentHeader

from retry_lab.contracts import Delivery, DeliveryMetadata, Envelope, PublishStatus
from retry_lab.transports.rabbitmq import RabbitTransport


URL = "amqp://127.0.0.1:5672/"
QUEUE = "retry-lab-run-a"
ENVELOPE = Envelope(
    run_id="run-a",
    scenario="inventory",
    event_id="event-a",
    operation_id="intent-a",
    operation_type="reserve_inventory",
    payload={"item_id": "sku-a", "quantity": 1},
)


class RabbitTransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.wire_channel = SimpleNamespace(
            is_closed=False, basic_ack=AsyncMock(), basic_reject=AsyncMock(),
        )
        self.queue = SimpleNamespace(consume=AsyncMock(return_value="consumer-a"))
        self.channel = SimpleNamespace(
            declare_queue=AsyncMock(return_value=self.queue),
            set_qos=AsyncMock(),
            default_exchange=SimpleNamespace(
                publish=AsyncMock(return_value=commands.Basic.Ack(delivery_tag=1)),
            ),
        )
        self.connection = SimpleNamespace(
            close=AsyncMock(), channel=AsyncMock(return_value=self.channel),
        )
        self.connect = self.enterContext(patch(
            "aio_pika.connect", new_callable=AsyncMock, return_value=self.connection,
        ))
        self.robust_connect = self.enterContext(patch(
            "aio_pika.connect_robust", new_callable=AsyncMock,
            side_effect=AssertionError("automatic reconnection can mask a lost channel"),
        ))
        self.publish = self.channel.default_exchange.publish

    def incoming(self, body, *, tag=3, redelivered=False):
        frame = commands.Basic.Deliver(
            consumer_tag="consumer-a", delivery_tag=tag,
            redelivered=redelivered, exchange="", routing_key=QUEUE,
        )
        return IncomingMessage(DeliveredMessage(
            frame, ContentHeader(body_size=len(body)), body, self.wire_channel,
        ))

    async def deliver(self, incoming):
        (callback,), options = self.queue.consume.await_args
        self.assertIs(options["no_ack"], False)
        await callback(incoming)

    async def test_routed_confirm_carries_persistent_mandatory_envelope(self):
        async with RabbitTransport(URL, QUEUE) as transport:
            receipt = await transport.publish(ENVELOPE, attempt_id="attempt-a", timeout=0.25)

        self.connect.assert_awaited_once_with(URL)
        self.robust_connect.assert_not_awaited()
        self.connection.channel.assert_awaited_once_with(
            publisher_confirms=True, on_return_raises=True,
        )
        self.channel.declare_queue.assert_awaited_once_with(
            QUEUE, durable=True, exclusive=False, auto_delete=False,
            arguments={"x-queue-type": "classic"},
        )
        self.assertEqual((receipt.attempt_id, receipt.destination, receipt.status),
                         ("attempt-a", QUEUE, PublishStatus.CONFIRMED))
        self.assertEqual(receipt.native, {"routed": True})
        self.assertEqual(self.publish.await_count, 1)
        (message,), options = self.publish.await_args
        self.assertIs(message.delivery_mode, DeliveryMode.PERSISTENT)
        self.assertEqual(message.message_id, "attempt-a")
        self.assertEqual(message.body, ENVELOPE.to_bytes())
        self.assertEqual(options, {"routing_key": QUEUE, "mandatory": True, "timeout": 0.25})
        self.connection.close.assert_awaited_once()

    async def test_unroutable_return_is_not_a_positive_confirm(self):
        # aiormq associates Basic.Return with the publish future ahead of its later Basic.Ack.
        frame = commands.Basic.Return(
            reply_code=312, reply_text="NO_ROUTE", exchange="", routing_key=QUEUE,
        )
        body = ENVELOPE.to_bytes()
        self.publish.side_effect = PublishError(
            DeliveredMessage(frame, ContentHeader(body_size=len(body)), body, self.wire_channel),
            frame,
        )
        async with RabbitTransport(URL, QUEUE) as transport:
            receipt = await transport.publish(ENVELOPE)
        self.assertIs(receipt.status, PublishStatus.RETURNED)
        self.assertEqual(receipt.native, {"routed": False})
        self.publish.assert_awaited_once()

    async def test_negative_and_unknown_confirms_do_not_retry(self):
        nack = commands.Basic.Nack(delivery_tag=1)
        outcomes = (
            (nack, PublishStatus.NACKED),
            (DeliveryError(None, nack), PublishStatus.NACKED),
            (None, PublishStatus.UNKNOWN),
            (True, PublishStatus.UNKNOWN),
            (TimeoutError(), PublishStatus.UNKNOWN),
            (ChannelInvalidStateError(), PublishStatus.UNKNOWN),
            (ConnectionResetError(), PublishStatus.UNKNOWN),
        )
        attempt_ids = set()
        async with RabbitTransport(URL, QUEUE) as transport:
            for result, expected in outcomes:
                with self.subTest(result=result):
                    self.publish.side_effect = [result]
                    self.publish.reset_mock()
                    receipt = await transport.publish(ENVELOPE)
                    self.assertIs(receipt.status, expected)
                    self.assertNotIn(receipt.attempt_id, attempt_ids)
                    self.assertEqual(self.publish.await_args.args[0].message_id, receipt.attempt_id)
                    attempt_ids.add(receipt.attempt_id)
                    self.publish.assert_awaited_once()

    async def test_consumer_readiness_waits_for_registration_with_prefetch_one(self):
        consumer_entered = asyncio.Event()
        broker_ready = asyncio.Event()

        async def register(*args, **kwargs):
            consumer_entered.set()
            await broker_ready.wait()
            return "consumer-a"

        self.queue.consume.side_effect = register
        async with RabbitTransport(URL, QUEUE) as transport:
            self.queue.consume.assert_not_awaited()
            listener = asyncio.create_task(transport.start_consumer())
            try:
                async with asyncio.timeout(1):
                    await consumer_entered.wait()
                self.assertFalse(listener.done())
                self.channel.set_qos.assert_awaited_once_with(prefetch_count=1)
            finally:
                broker_ready.set()
                await listener

    async def test_only_the_received_channel_delivery_can_be_acknowledged(self):
        incoming = self.incoming(b"wire body untouched", tag=9, redelivered=True)
        async with RabbitTransport(URL, QUEUE) as transport:
            await transport.start_consumer()
            await self.deliver(incoming)
            delivery = await transport.receive()
            self.assertEqual(delivery, Delivery(b"wire body untouched", DeliveryMetadata(9, True)))
            attempts = []
            with self.assertRaises(ValueError):
                await transport.ack(Delivery(delivery.body, delivery.metadata), on_attempt=lambda: attempts.append(9))
            self.wire_channel.basic_ack.assert_not_awaited()
            self.assertEqual(attempts, [])

            await transport.ack(delivery, on_attempt=lambda: attempts.append(9))
            self.assertEqual(attempts, [9])
            with self.assertRaises(ValueError):
                await transport.ack(delivery)

        self.wire_channel.basic_ack.assert_awaited_once_with(delivery_tag=9, multiple=False)
        self.wire_channel.basic_reject.assert_not_awaited()
        self.publish.assert_not_awaited()

    async def test_reject_requests_terminal_settlement_without_requeue(self):
        async with RabbitTransport(URL, QUEUE) as transport:
            await transport.start_consumer()
            await self.deliver(self.incoming(b"malformed envelope", tag=6))
            delivery = await transport.receive()
            await transport.reject(delivery)

        self.wire_channel.basic_ack.assert_not_awaited()
        self.wire_channel.basic_reject.assert_awaited_once_with(delivery_tag=6, requeue=False)
        self.publish.assert_not_awaited()

    async def test_unsettled_delivery_stays_with_broker_on_disconnect(self):
        async with RabbitTransport(URL, QUEUE) as transport:
            await transport.start_consumer()
            await self.deliver(self.incoming(b"delivered before worker exit"))
            await transport.receive()

        self.connection.close.assert_awaited_once()
        self.wire_channel.basic_ack.assert_not_awaited()
        self.wire_channel.basic_reject.assert_not_awaited()
        self.publish.assert_not_awaited()

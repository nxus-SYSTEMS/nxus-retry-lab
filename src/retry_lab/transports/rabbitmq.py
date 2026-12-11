"""Publish and settle immutable envelopes on a run's RabbitMQ queue."""

from __future__ import annotations

import asyncio
from typing import Callable
from uuid import uuid4

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractConnection, AbstractIncomingMessage, AbstractQueue
from aio_pika.exceptions import AMQPError, ChannelInvalidStateError, DeliveryError, PublishError
from pamqp import commands

from retry_lab.contracts import Delivery, DeliveryMetadata, Envelope, PublishReceipt, PublishStatus


class RabbitTransport:
    """Own one connection and a run-scoped classic queue binding."""

    def __init__(self, url: str, queue: str):
        self._url = url
        self._name = queue
        self._connection: AbstractConnection | None = None
        self._channel: AbstractChannel | None = None
        self._queue: AbstractQueue | None = None
        self._consumer_lock = asyncio.Lock()
        self._inbox: asyncio.Queue[AbstractIncomingMessage] | None = None
        self._pending: tuple[Delivery, AbstractIncomingMessage] | None = None

    async def __aenter__(self) -> RabbitTransport:
        if self._connection is not None:
            raise RuntimeError("RabbitMQ transport is already open")

        # A replacement worker must register its own consumer after the old connection closes.
        connection = await aio_pika.connect(self._url)
        try:
            channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
            queue = await channel.declare_queue(
                self._name, durable=True, exclusive=False, auto_delete=False,
                arguments={"x-queue-type": "classic"},
            )
        except BaseException:
            await connection.close()
            raise

        self._connection, self._channel, self._queue = connection, channel, queue
        return self

    async def __aexit__(self, *_):
        connection = self._connection
        self._connection = self._channel = self._queue = None
        self._inbox = self._pending = None
        if connection is not None:
            # Closing leaves any unacked message to the broker's redelivery mechanism.
            await connection.close()

    async def publish(
        self, envelope: Envelope, *, attempt_id: str | None = None, timeout: float = 10.0,
    ) -> PublishReceipt:
        channel = self._channel
        if channel is None:
            raise RuntimeError("Open the RabbitMQ transport before publishing")

        if attempt_id is None:
            attempt_id = uuid4().hex
        message = aio_pika.Message(
            envelope.to_bytes(), content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT, message_id=attempt_id,
        )

        try:
            frame = await channel.default_exchange.publish(
                message, routing_key=self._name, mandatory=True, timeout=timeout,
            )
        except PublishError:
            # RabbitMQ returns an unroutable mandatory message before its confirmation.
            status = PublishStatus.RETURNED
        except DeliveryError as error:
            status = (
                PublishStatus.NACKED if isinstance(error.frame, (commands.Basic.Nack, commands.Basic.Reject))
                else PublishStatus.UNKNOWN
            )
        except (AMQPError, ChannelInvalidStateError, OSError):
            status = PublishStatus.UNKNOWN
        else:
            if isinstance(frame, commands.Basic.Ack):
                status = PublishStatus.CONFIRMED
            elif isinstance(frame, (commands.Basic.Nack, commands.Basic.Reject)):
                status = PublishStatus.NACKED
            else:
                status = PublishStatus.UNKNOWN

        return PublishReceipt(attempt_id, self._name, status, {"routed": status == PublishStatus.CONFIRMED})

    async def start_consumer(self) -> None:
        """Return after the broker has accepted an explicit manual-ack consumer."""
        async with self._consumer_lock:
            channel, queue = self._channel, self._queue
            if channel is None or queue is None:
                raise RuntimeError("Open the RabbitMQ transport before consuming")
            if self._inbox is not None:
                return

            inbox: asyncio.Queue[AbstractIncomingMessage] = asyncio.Queue()

            async def enqueue(message: AbstractIncomingMessage) -> None:
                inbox.put_nowait(message)

            await channel.set_qos(prefetch_count=1)
            await queue.consume(enqueue, no_ack=False)
            self._inbox = inbox

    async def receive(self) -> Delivery:
        inbox = self._inbox
        if inbox is None:
            raise RuntimeError("Start the RabbitMQ consumer before receiving")
        if self._pending is not None:
            raise RuntimeError("Settle the outstanding RabbitMQ delivery before receiving again")

        message = await inbox.get()
        tag = message.delivery_tag
        if tag is None or tag <= 0 or message.redelivered is None:
            raise RuntimeError("RabbitMQ delivery metadata is missing or invalid")
        delivery = Delivery(message.body, DeliveryMetadata(tag, message.redelivered))
        self._pending = (delivery, message)
        return delivery

    def _take_pending(self, delivery: Delivery) -> AbstractIncomingMessage:
        pending = self._pending
        if pending is None or pending[0] is not delivery:
            raise ValueError("Expected the outstanding delivery from this RabbitMQ consumer")
        self._pending = None
        return pending[1]

    async def ack(self, delivery: Delivery, *, on_attempt: Callable[[], None] | None = None) -> None:
        message = self._take_pending(delivery)
        if on_attempt is not None:
            on_attempt()
        await message.ack(multiple=False)

    async def reject(self, delivery: Delivery) -> None:
        await self._take_pending(delivery).reject(requeue=False)

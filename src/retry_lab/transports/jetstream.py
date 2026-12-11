"""Publish and settle immutable envelopes through a run's JetStream durable."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import TYPE_CHECKING
from uuid import uuid4

from retry_lab.contracts import (
    Delivery,
    DeliveryMetadata,
    Envelope,
    PublishReceipt,
    PublishStatus,
    jetstream_destination,
)

if TYPE_CHECKING:
    from nats.aio.client import Client
    from nats.aio.msg import Msg
    from nats.js.client import JetStreamContext


_ACK_WAIT_SECONDS = 30
_MAX_DELIVERIES = 3
_REQUEST_TIMEOUT = 2.0


async def _ignore_client_error(_error: Exception) -> None:
    # Report operations through sanitized exceptions rather than nats.py's logging callback.
    pass


class JetStreamTransport:
    """Use one connection to a stream and pull durable owned by the trial."""

    def __init__(self, url: str, name: str):
        self._url = url
        self._name = name
        self._destination = jetstream_destination(name)
        self._connection: Client | None = None
        self._context: JetStreamContext | None = None
        self._subscription: JetStreamContext.PullSubscription | None = None
        self._consumer_lock = asyncio.Lock()
        self._pending: tuple[Delivery, Msg] | None = None
        self._prepared = False

    async def __aenter__(self) -> JetStreamTransport:
        if self._connection is not None:
            raise RuntimeError("JetStream transport is already open")
        try:
            import nats
            from nats.errors import Error as NatsError
        except ModuleNotFoundError:
            raise RuntimeError("JetStream requires the broker-comparison extra") from None

        try:
            connection = await nats.connect(
                self._url,
                allow_reconnect=False,
                connect_timeout=_REQUEST_TIMEOUT,
                error_cb=_ignore_client_error,
            )
        except (NatsError, OSError, ValueError):
            raise RuntimeError("Could not open the JetStream connection") from None
        self._connection = connection
        self._context = connection.jetstream(timeout=_REQUEST_TIMEOUT)
        return self

    async def __aexit__(self, *_):
        connection = self._connection
        self._connection = self._context = self._subscription = self._pending = None
        self._prepared = False
        if connection is not None:
            # Leaving a delivery outstanding lets the original durable's AckWait expire.
            await connection.close()

    def _open_context(self) -> JetStreamContext:
        if self._context is None:
            raise RuntimeError("Open the JetStream transport before using it")
        return self._context

    async def prepare(self) -> None:
        """Create a new stream and its durable before the publisher sends anything."""
        context = self._open_context()
        from nats.errors import Error as NatsError
        from nats.js import api
        from nats.js.errors import NotFoundError

        subject = self._destination["subject"]
        stream = self._destination["stream"]
        durable = self._destination["consumer"]
        try:
            await context.stream_info(stream)
        except NotFoundError:
            pass
        except (NatsError, OSError):
            raise RuntimeError("Could not verify a fresh JetStream trial stream") from None
        else:
            raise RuntimeError("JetStream trial stream already exists")

        try:
            await context.add_stream(config=api.StreamConfig(
                name=stream,
                subjects=[subject],
                storage=api.StorageType.FILE,
                retention=api.RetentionPolicy.LIMITS,
                num_replicas=1,
            ))
            await context.add_consumer(stream, config=api.ConsumerConfig(
                name=durable,
                durable_name=durable,
                filter_subject=subject,
                ack_policy=api.AckPolicy.EXPLICIT,
                ack_wait=_ACK_WAIT_SECONDS,
                max_deliver=_MAX_DELIVERIES,
                max_ack_pending=1,
            ))
        except (NatsError, OSError):
            raise RuntimeError("Could not prepare the JetStream stream and durable") from None
        self._prepared = True

    async def publish(
        self, envelope: Envelope, *, attempt_id: str | None = None, timeout: float = 10.0,
    ) -> PublishReceipt:
        context = self._open_context()
        if not self._prepared:
            raise RuntimeError("Prepare the JetStream trial before publishing")
        from nats.errors import Error as NatsError
        from nats.js.errors import APIError, NoStreamResponseError

        if attempt_id is None:
            attempt_id = uuid4().hex
        stream = self._destination["stream"]
        try:
            response = await context.publish(
                self._destination["subject"],
                envelope.to_bytes(),
                stream=stream,
                timeout=timeout,
                headers={"Nats-Msg-Id": envelope.event_id},
            )
        except NoStreamResponseError:
            return PublishReceipt(attempt_id, self._name, PublishStatus.RETURNED)
        except APIError as error:
            status = (
                PublishStatus.NACKED
                if error.code is not None and 400 <= error.code < 500
                else PublishStatus.UNKNOWN
            )
            return PublishReceipt(attempt_id, self._name, status)
        except (NatsError, OSError, ValueError, TypeError):
            return PublishReceipt(attempt_id, self._name, PublishStatus.UNKNOWN)

        if (
            response.stream != stream
            or type(response.seq) is not int
            or response.seq <= 0
            or (response.duplicate is not None and type(response.duplicate) is not bool)
        ):
            return PublishReceipt(attempt_id, self._name, PublishStatus.UNKNOWN)
        native = {"stream": stream, "stream_sequence": response.seq}
        if response.duplicate is not None:
            native["duplicate"] = response.duplicate
        status = PublishStatus.UNKNOWN if response.duplicate else PublishStatus.CONFIRMED
        return PublishReceipt(attempt_id, self._name, status, native)

    async def start_consumer(self) -> None:
        """Bind to the existing durable without recreating a missing consumer."""
        context = self._open_context()
        from nats.errors import Error as NatsError
        from nats.js.api import AckPolicy

        stream = self._destination["stream"]
        durable = self._destination["consumer"]
        async with self._consumer_lock:
            if self._subscription is not None:
                return
            try:
                # The bind call itself subscribes an inbox but does not verify the durable exists.
                info = await context.consumer_info(stream, durable)
                config = info.config
                if (
                    info.stream_name != stream
                    or info.name != durable
                    or config.durable_name != durable
                    or config.filter_subject != self._destination["subject"]
                    or config.deliver_subject
                    or config.ack_policy != AckPolicy.EXPLICIT
                    or config.ack_wait != _ACK_WAIT_SECONDS
                    or config.max_deliver != _MAX_DELIVERIES
                    or config.max_ack_pending != 1
                    or config.backoff
                ):
                    raise RuntimeError("JetStream durable does not match the trial configuration")
                self._subscription = await context.pull_subscribe_bind(consumer=durable, stream=stream)
            except (NatsError, OSError):
                raise RuntimeError("Could not bind the existing JetStream durable") from None

    async def receive(self, *, timeout: float = 45.0) -> Delivery:
        subscription = self._subscription
        if subscription is None:
            raise RuntimeError("Start the JetStream consumer before receiving")
        if self._pending is not None:
            raise RuntimeError("Settle the outstanding JetStream delivery before receiving again")
        from nats.errors import Error as NatsError

        try:
            messages = await subscription.fetch(batch=1, timeout=timeout)
        except TimeoutError:
            raise TimeoutError("JetStream delivery did not arrive before the deadline") from None
        except (NatsError, OSError):
            raise RuntimeError("Could not receive from the JetStream durable") from None
        if len(messages) != 1:
            raise RuntimeError("Expected one JetStream delivery")

        message = messages[0]
        try:
            metadata = message.metadata
        except (NatsError, ValueError, OverflowError, OSError):
            raise RuntimeError("JetStream delivery metadata is missing or invalid") from None
        stream_sequence = metadata.sequence.stream
        consumer_sequence = metadata.sequence.consumer
        delivery_count = metadata.num_delivered
        if (
            message.subject != self._destination["subject"]
            or metadata.stream != self._destination["stream"]
            or metadata.consumer != self._destination["consumer"]
            or any(type(value) is not int or value <= 0
                   for value in (stream_sequence, consumer_sequence, delivery_count))
        ):
            raise RuntimeError("JetStream delivery does not match the trial destination")

        native = {
            "stream": metadata.stream,
            "consumer": metadata.consumer,
            "stream_sequence": stream_sequence,
            "consumer_sequence": consumer_sequence,
            "delivery_count": delivery_count,
        }
        delivery = Delivery(message.data, DeliveryMetadata(consumer_sequence, delivery_count > 1, native))
        self._pending = delivery, message
        return delivery

    def _take_pending(self, delivery: Delivery) -> Msg:
        pending = self._pending
        if pending is None or pending[0] is not delivery:
            raise ValueError("Expected the outstanding delivery from this JetStream consumer")
        self._pending = None
        return pending[1]

    async def ack(
        self, delivery: Delivery, *, on_attempt: Callable[[], None] | None = None, timeout: float = 1.0,
    ) -> str:
        message = self._take_pending(delivery)
        from nats.errors import Error as NatsError

        # No suspension between recording the attempt and entering the client call.
        if on_attempt is not None:
            on_attempt()
        try:
            await message.ack_sync(timeout=timeout)
        except (NatsError, OSError):
            return "unknown"
        return "confirmed"

    async def reject(self, delivery: Delivery) -> None:
        """Request terminal settlement for an unprocessable delivery."""
        message = self._take_pending(delivery)
        from nats.errors import Error as NatsError

        try:
            await message.term()
        except (NatsError, OSError):
            raise RuntimeError("Could not terminate the JetStream delivery") from None

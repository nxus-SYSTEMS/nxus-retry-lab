# Acknowledgments

Thanks to the maintainers of the projects that informed the Retry Lab design:

- Christian Software’s RabbitMQ/PostgreSQL example shows a real broker redelivering a message after a database commit and before acknowledgment. It was the closest reference for the Alpha crash boundary. [Christian Software manual repository](https://github.com/christianrss/manual) · [RabbitMQ/PostgreSQL integration test](https://github.com/christianrss/manual/blob/main/tests/test_rabbitmq_postgres_integration.py#L434-L456)
- `effect-queue` demonstrates killing real worker processes and checking durable state independently. Its SQLite outbox and inbox informed the lab’s approach to testing crash recovery. [effect-queue](https://github.com/jamarius-fortson/effect-queue)
- The Post-Commit Retry & Idempotency Lab illustrates the lost-response case with Python and SQLite, including repeated requests, idempotency keys, and conflicting payloads. It provided a conceptual comparison for the broker-based scenarios. [agent-retry-idempotency-lab](https://github.com/fabioffigueiredo/agent-retry-idempotency-lab)
- The NATS Python client’s JetStream publishing example shows broker-side duplicate detection with `Nats-Msg-Id`. It is a reference for a future comparison with the same crash and business invariant. [NATS Python client](https://github.com/nats-io/nats.py) · [JetStream deduplication example](https://github.com/nats-io/nats.py/blob/main/examples/docs/learn_jetstream_publishing_dedup.py)

The RabbitMQ Alpha uses `aio-pika` for AMQP and Psycopg for PostgreSQL. [aio-pika](https://github.com/mosquito/aio-pika) · [Psycopg](https://github.com/psycopg/psycopg)

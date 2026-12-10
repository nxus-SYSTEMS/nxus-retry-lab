# Retry lab architecture

[Editable SVG illustration](architecture.svg)

The local CLI launches the Python supervisor. The supervisor publishes one persistent message to the run-scoped RabbitMQ queue and starts an isolated consumer. RabbitMQ confirms the publish and delivers the original request.

The worker uses a PostgreSQL transaction for the business effect. In protected mode, it commits the delivery receipt and stable operation result in that same transaction. The worker then signals the post-commit, pre-acknowledgment checkpoint and waits. The supervisor independently reads committed rows through a separate read-only PostgreSQL connection and confirms the forced worker exit.

A replacement worker uses the same queue and database namespace. RabbitMQ delivers the original message again with its redelivery flag. The replacement attempts acknowledgment after handling it, and the verifier reads the committed rows again. The trace records the acknowledgment attempt and leaves broker receipt unknown.

The supervisor exports a comparison index, readback references, and traces. The offline reader checks the saved bundle without connecting to the live services.

[Runner](../src/retry_lab/runner.py) · [RabbitMQ transport](../src/retry_lab/transports/rabbitmq.py) · [PostgreSQL store](../src/retry_lab/store.py) · [Offline verifier](../src/retry_lab/trace.py)

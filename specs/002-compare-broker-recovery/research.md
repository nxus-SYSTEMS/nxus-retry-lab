# Phase 0 Research · Retry Lab Broker Comparison

Reviewed 2026-12-10 against the [clarified specification](spec.md) and [verified Alpha execution](../../evidence/qualification/convergence-verification.json). The choices below are planned designs. The first live JetStream run will qualify the client, image and timer choices.

## Broker parity and worker replacement

**Decision** · Reuse the same inventory contract, PostgreSQL state checks and post-commit fault for both adapters. Give JetStream one file-backed stream and one named durable pull consumer per trial. Use one run-specific subject, one message per fetch, explicit acknowledgments, and at most one pending acknowledgment. Create the stream and consumer before the single publish. Both workers bind to the same existing consumer. Set a finite delivery limit of three so the expected retry can occur. Treat any extra observed delivery as incomplete. Omit redelivery backoff and progress acknowledgments, which could change the acknowledgment timer.

**Rationale** · JetStream can redeliver after its acknowledgment wait, using a delivery count and stable stream sequence. RabbitMQ can requeue an unacknowledged delivery when its channel or connection closes and mark the subsequent delivery as redelivered. These different observations support the same proof when the application fault, request and independent committed effects match. [JetStream delivery and acknowledgment](https://docs.nats.io/learn/jetstream/delivery-and-acknowledgment) · [Durable pull consumers](https://docs.nats.io/learn/jetstream/pull-consumers) · [RabbitMQ consumer acknowledgments](https://www.rabbitmq.com/docs/confirms#when-consumers-fail-or-lose-connection-automatic-requeueing)

**Alternatives considered** · An ephemeral or newly created consumer could provide a fresh delivery without proving recovery of the original pending request. Negative acknowledgment, timer extension, consumer reset or a second publish introduces a different event into the controlled failure.

## Publication, message identity and acknowledgment

**Decision** · Record exactly one publisher attempt with the broker's positive response. On JetStream, check the expected stream, its recorded stream sequence and a non-duplicate PubAck. Bind both deliveries to that stream sequence, the same named consumer, delivery counts 1 and 2, and the same immutable request body and application identities. On RabbitMQ, keep the routed positive publisher confirmation, the original/redelivery flags and channel-local delivery evidence. Record the replacement's acknowledgment attempt at the adapter's client-call boundary, with a separately observed response or timeout where available. For JetStream use a bounded `ack_sync()` to capture a server response when received. Preserve confirmation as unknown on timeout, and retain the attempt and the independent readback. RabbitMQ's client attempt has unknown server receipt unless a separate confirming observation exists.

**Rationale** · Application IDs prove request equivalence within a trial. Broker-native fields prove redelivery. The response to an acknowledgment provides different evidence from a committed inventory count. A file-stream PubAck is acceptance evidence for this worker-crash experiment. Host or broker failure durability requires separate qualification. A second publisher attempt makes a trial incomplete even if duplicate publishing was suppressed. [JetStream publication responses](https://docs.nats.io/learn/jetstream/publishing) · [Client metadata and acknowledgment API](https://nats-io.github.io/nats.py/modules.html) · [JetStream acknowledgment behavior](https://docs.nats.io/learn/jetstream/acknowledgment) · [RabbitMQ publisher confirms](https://www.rabbitmq.com/docs/confirms#publisher-confirms)

**Alternatives considered** · Client return, broker acceptance, delivery, and business commit are separate observations. Consumer sequence advances between JetStream deliveries. Stream length under limits retention cannot establish acknowledgment or application state. [JetStream retention policies](https://docs.nats.io/learn/jetstream/retention-policies)

## Local provisioning and compatibility

**Decision** · Use the official NATS Server `2.15.3-alpine` image on the existing local Docker network and the published `nats-py==2.17.0` package, gated by the `broker-comparison` extra. Resolve and record the actual ARM64 image digest before the first live run. Keep RabbitMQ and PostgreSQL pins, CPython 3.11, and the project-local lock workflow. Keep new imports lazy so startup of the existing profile and offline reporting do not need the extra.

**Rationale** · The official image matrix includes ARM64 and the client package explicitly supports Python 3.11. The existing Compose ownership and independent SQL checks provide a smaller adoption path than another launcher or database. [Official NATS image manifest](https://raw.githubusercontent.com/docker-library/official-images/master/library/nats) · [NATS Server release](https://github.com/nats-io/nats-server/releases/tag/v2.15.3) · [Client release metadata](https://pypi.org/project/nats-py/2.17.0/)

**Alternatives considered** · Core NATS does not supply the durable stream and acknowledgment lifecycle exercised here. Public endpoints or ambient credentials would defeat the owned, reproducible local boundary. A dedicated network or runner for each broker would duplicate the common controls.

## Deadlines and repeatability

**Decision** · Start JetStream with a 30-second acknowledgment wait and give the replacement an observation window up to 45 seconds, capped by a 150-second run deadline. Give both brokers the same supervisor phase bounds for this comparison. Keep teardown on its own budget. Inherit the existing separate PostgreSQL and worker boundaries. Qualify these defaults on the test host against the exact server and client pins.

**Rationale** · The normal checkpoint budgets allow up to 15 seconds for the commit and gate, 5 seconds for the parked-worker readback and 5 seconds for confirmed forced exit after first delivery. Each phase consumes the common trial ceiling. The initial JetStream setting leaves margin for that boundary and the replacement can wait through the server timer. Observed delivery must still follow confirmed exit. An expired wait records the actual phase and leaves unmatched evidence incomplete.

**Alternatives considered** · RabbitMQ can react to connection closure before JetStream's timer expires. Requiring the same retry latency would compare a property this feature does not need. Forcing a negative acknowledgment to accelerate delivery would change the failure being tested.

## Evidence format

**Decision** · Write v2 for four-run comparisons and select its verifier by the comparison index version. Preserve the legacy v1 commands, bundle format and reader. Reuse effect-validation and file-integrity primitives. Keep historical Alpha results and old capture bytes unmodified.

**Rationale** · Current v1 identifies legs by protection mode and validates RabbitMQ-specific facts. An explicit broker and mode pair in v2 allows four independently attributable trials and clear incomplete results. [Alpha evidence contract](../001-retry-recovery-lab/contracts/message-evidence.md)

**Alternatives considered** · Relabeling v1 RabbitMQ fields as interchangeable broker metadata would hide important differences. A separate reporting tool would duplicate file validation and make offline review less predictable.

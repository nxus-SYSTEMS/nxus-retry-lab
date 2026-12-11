# Data Model · Retry Lab Broker Comparison

[Specification](spec.md) · [Evidence contract](contracts/comparison-evidence.md)

| Entity | Identity and fields | Invariant |
| --- | --- | --- |
| Comparison | Unique comparison ID, inventory fixture digest, initial stock and quantity, crash checkpoint, source identity, shared input identity, four slots, recomputed verdict | Slots are the Cartesian product of two brokers and two protection modes. Each slot has one run or a specific unstarted reason. |
| Run slot | Broker, protection mode, optional run ID, trial status, gaps and observed contradictions | A duplicate, substituted or unknown slot cannot contribute verification. Missing or unmatched proof takes precedence in the overall verdict. |
| Trial | Unique run ID, comparison ID, broker, protection mode, owned DB namespace, broker destination, snapshot references, observed checkpoints and exits | The replacement uses the same destination and durable context as the first worker. Each trial keeps independent state. |
| Reservation intent | Immutable event ID, operation ID, operation type, canonical item and positive unit quantity, digest of original payload | Event ID, operation ID and digest stay equal within a run. Across runs compare canonical operation fields and fixture digest. The encoded body digest may include each distinct run ID. |
| Publication | Trial and attempt IDs, destination, event and operation identities, accepted or uncertain observation, broker-native fields | A verified trial has exactly one publisher attempt with broker acceptance. A second attempt invalidates comparability even with broker-side deduplication. |
| Delivery observation | Worker instance, phase, original event and operation identities, payload digest, tagged broker-native fields | RabbitMQ uses delivery tag and redelivery flag with channel scope. JetStream uses stream, consumer, stream sequence, consumer sequence and delivery count. |
| Application result | Applied or replayed outcome, reservation ID, client acknowledgment attempt and optional broker receipt observation | Protected recovery returns the original result for the operation in that trial. The client acknowledgment attempt is independent evidence of a client action. |
| Independent readback | Stage (`initial`, `at_checkpoint`, `after_recovery`), observed item and stock, reservation identities and quantities, operation binding and stable receipt/result where applicable | A matched start has stock 10 and zero reservations. Expected checkpoint is 9 with one reservation. Expected protected recovery keeps that original at 9. Expected naïve recovery reaches 8 with two distinct IDs, including the original. The record can represent well-formed contradictory values. |
| Evidence bundle | Index, relative and hashed report/manifest/trace paths, version, source revision and source state | A valid result must be reconstructible from the referenced observations offline. Unreviewed source attribution is diagnostic. |

## Run state and storage

1. Validate the fixture once before any run mutation. Create a separate run namespace and broker destination for each slot, bound to one scenario and one protection mode. Use a project-owned PostgreSQL database and the existing inventory and identity rules. Independently read the committed starting state and bind it to that slot before publishing.
2. Record the only publish attempt and broker acceptance. Record the first worker and its first delivery. Hold after commit, capture the independent checkpoint read and witness forced exit before starting replacement.
3. Attach the replacement to the original delivery context. Record real redelivery, apply or replay the original operation, record the acknowledgment attempt and any separately observed confirmation, then capture independent final readback and worker exit.
4. Preserve observations from all slots. Available evidence can establish a contradiction in an observed slot while the overall comparison remains incomplete.

The comparison records broker identity in run and evidence metadata. Keep the Alpha application envelope and store identity semantics. PostgreSQL uses the existing per-run isolation, transaction and protection-mode checks. A v2 projection adds broker and slot attribution to evidence. [Alpha data model](../001-retry-recovery-lab/data-model.md)

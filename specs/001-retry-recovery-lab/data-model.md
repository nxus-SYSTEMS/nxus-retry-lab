# Data Model: nxus-retry-lab Alpha

This is the logical storage design for [FR-002–FR-007](spec.md#functional-requirements). All data is synthetic and local. These shapes are design contracts. Migrations belong to implementation.

## Scope and identity

| Entity | Fields and constraints |
| --- | --- |
| Comparison | `comparison_id`, scenario, fixture SHA-256 and fault schedule. Links one naïve and one protected run with different run IDs and isolated state. |
| Run | `run_id`, scenario, mode, seed fixture digest, fault schedule, and owner reference. A namespace maps the run to its queue and database rows. Logical consumer identity is stable across worker replacement. |
| Event receipt | Unique `(run_id, logical_consumer_id, event_id)`. Stores canonical event semantics and a reference to the stable operation result. Compares typed semantics including the operation key. Transport metadata stays outside the identity comparison. |
| Operation result | Unique `(run_id, operation_type, operation_id)`. Stores canonical operation intent and the stable business result. An event ID is not part of operation equivalence. Completed outcome data is immutable. |
| Terminal delivery diagnostic | Run, event and operation identities, logical consumer, conflict kind, safe comparison reference, and observation reference. It preserves the original accepted receipt/result and contains no raw payload, personal data, or secret. Repeated observation of the same unchanged conflict may be folded without changing the business store. |
| Stock item and reservation | Stock uses `(run_id, item_id)` and a nonnegative committed quantity. A reservation holds a distinct reservation ID, item, quantity, and intent reference. Only protected processing deduplicates business intent. Naïve processing keeps capacity rules and distinct business reservations. |
| Appointment and allocation | Appointment captures invented patient and location IDs, slot and stable appointment ID. An allocation holds an appointment reference and a unique `(run_id, resource_kind, resource_id, slot_start_utc)`. Patient, provider, room, and equipment use the same allocation rule. Location describes the booking and does not scope a capacity key. |
| Observations | Append-only run events and report references. The report consumes the contract in [Message and evidence](contracts/message-evidence.md). Worker-local logs cannot stand in for durable readback. |

Validate version, admitted IDs, operation type, and scenario-specific fields before effectful work. Inventory quantity is a positive integer. Scheduling uses one 30-minute half-open interval on the fixed UTC grid with a separate global resource ID for each kind. Normalize a valid offset-bearing timestamp to UTC and reject an unaligned or offset-less time. Treat location and changed slot as meaningful booking inputs. Exclude display metadata, transport delivery flags, receive counts, and harness timestamps from both comparisons. Version controls decoding. Compare the resulting typed semantics.

## Protected delivery lifecycle

1. Start the explicit outer delivery transaction on a connection with no pending transaction. Use an autocommit connection with explicit transaction blocks for writes so a prior query does not turn the outer block into a savepoint. Claim the event receipt key and then the operation key. Unique inserts arbitrate concurrent claims. After a lost claim, read the accepted binding in a new statement in the same Read Committed transaction.
2. If the event or operation semantics conflict, roll back any tentative receipt/operation writes and preserve the accepted binding. Record a separate terminal diagnostic durably and reject this delivery without requeue. Other valid requests in the run can proceed.
3. If the event is an exact committed replay, return its recorded operation result. A fresh event equivalent to a committed operation gets a receipt linked to that result. Neither path creates another business effect.
4. For a new valid operation, execute the business change in the same transaction and record the original stable result. Inventory uses a guarded stock change and reservation creation in that unit of work. Scheduling claims all resources in canonical order. An expected occupied key rolls back the entire attempted booking and its allocations before a stable capacity refusal is saved. Unexpected store errors roll back the delivery transaction.
5. Commit receipt, stable result, and any business change together. The precommit barrier follows the staged receipt, result, and business writes within the open outer transaction. A stop there leaves none of those new records. Release of a booking savepoint is an internal step. Observe successful outer commit before permitting acknowledgment. If the process dies at the postcommit barrier, the next delivery can recover the same result.
6. Separate application result from observed delivery disposition. A normal business refusal may be a stable committed result. An identity conflict describes invalid reuse on that delivery and must not replace the original result. An unknown commit or settlement outcome leaves the experiment incomplete until independently reconciled.

The naïve path processes each delivery using the same business mutation constraints, without using a prior operation result as replay protection. The independent verifier uses a separate, read-only database session and phase-specific snapshots. At the postcommit barrier it checks the first effect before the supervisor stops the worker. For a precommit crash it checks atomic rollback after exit and before restart. After recovery it verifies actual IDs, counts, quantities, and allocation sets. Snapshot provenance must distinguish durable reads from expected fixture values.

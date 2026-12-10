# Contract: immutable message and observation evidence

## Message envelope v1

| Field | Contract |
| --- | --- |
| `schema_version` | Integer `1`. Validate before processing. |
| `run_id`, `scenario` | Owned run identity and `inventory` or `scheduling`. A message cannot move across mode namespaces. |
| `event_id`, `operation_id`, `operation_type` | Immutable event, stable intent, and operation type. Validate run and scenario/type pairing. Broker redelivery preserves identity and body. A fresh event for one operation uses a distinct event ID and the same operation ID. |
| `payload` | Typed fields. Inventory uses item and quantity. Scheduling uses invented patient, provider, location, room, equipment IDs and aligned UTC slot. Validate and compare canonical semantics as defined in the [data model](../data-model.md). |

`reserve_inventory` and `book_appointment` are the proposed Alpha operation-type values. Both modes enforce business constraints. A publisher attempt is an observation, never an instruction to regenerate an event ID after ambiguous delivery.

## Observation stream v1

Each line is one JSON object with `schema_version`, `comparison_id`, `run_id`, `scenario`, `mode`, monotonically increasing `seq` within the run, `observed_at_utc`, `elapsed_ms`, `event_type`, and a typed `details` object. Include applicable worker instance, event, and operation IDs. The supervisor owns ordering and records the source of a fact, such as broker delivery metadata, an explicit worker report, confirmed process exit, or independent database read.

| Observations | Required content |
| --- | --- |
| `run_started` | Sanitized reproducible invocation, source commit and clean/dirty/unknown state, platform, exact Python and dependency/lock identity, verified service tags and digests, fixture digest, fault schedule, deadlines, and owned namespace. |
| `publish_attempted`, `publish_confirmed`, `publish_failed` | Attempt ID, destination, event and operation IDs, and observed confirmation/return outcome. A positive confirm after an unroutable return cannot qualify. Missing outcome stays unknown. |
| `worker_ready`, `delivery_received`, `commit_observed`, `checkpoint_observed`, `worker_exited` | Distinct worker instance, delivery coordinates scoped to its channel, broker redelivery flag, checkpoint name and verified precondition, immutable message-body digest, and observed process exit outcome. Record the A05 barrier after the writes are staged inside the open outer transaction. Correlate delivery with immutable identities and record the replacement as a new worker. |
| `readback_observed` | Label `at_checkpoint`, `after_exit_before_restart` for rollback, or `after_recovery`. Record independent connection provenance, read phase, committed counts, domain identifiers, and stable result/capacity fields needed by the case. |
| `delivery_result`, `ack_attempted`, `terminal_reject_attempted` | Application result (for example original ID, resource refusal, or identity conflict), apply/replay/disposition, and observed client settlement attempt. A separate genuinely observed broker signal is required for any broker-settlement claim. |
| `run_finished` | Verified, failed, or incomplete result and precise reason. Record measured deadline expirations and unknown observations without inventing absent facts. |

Confirm the original event and operation IDs and body digest, the causal ordering of the checkpoint/exit/replacement, and one publisher attempt for each A01/A02/A07 comparison leg. Where available, queue ready/unacknowledged counts provide corroboration without consuming a message. They cannot distinguish acknowledgment from discard on their own. Verify at-checkpoint and final committed state using both independent readback and an explicitly labeled expected outcome. For A05, require the independent post-exit/pre-restart read to show no partial write.

## Comparison, sharing, and offline validation

The first implementation slice writes the comparison index, run manifests and concise report. A complete index joins both run manifests, traces and the report by relative paths and SHA-256 digests. An incomplete index references available artifacts with hashes and records missing phases or legs explicitly so it can be inspected offline without claiming a verified comparison. Each required observation must belong to the designated run and scenario. Check one leg per mode, distinct namespaces, and matching fixture and failure window before interpreting differences. Missing, inconsistent, truncated, or substituted observations cannot pass. An observed result contrary to expectation is a failed assertion. An unresolved effect or missing proof is incomplete. The report states the distinction and links the evidence.

Run into a fresh output outside the checkout directory and promote one reviewed comparison per verified scenario into the retained evidence tree. Preserve the exact source revision, observed time, requirements/cases covered, and limitations. Treat a dirty or unknown revision as diagnostic evidence with an explicit limitation, pending a reviewable source-bound run. Keep credentials, user paths, raw arguments/environment output, and personal identifiers out of the retained material. The producer scene manifest maps each observed claim to that source/run and trace event or ledger query, with explicit live, recorded replay, or illustration labels. This contract grants no publication authority.

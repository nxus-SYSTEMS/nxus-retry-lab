# Contract · Scheduling comparison evidence

[Feature scope](../spec.md) · [Data model](../data-model.md) · [CLI contract](runner-cli.md)

## Bundle and compatibility

Use the existing v2 `comparison.json` entry point, hashed manifest and JSONL artifact references, report, exact two-broker by two-mode slot matrix, and unstarted reasons. Admit a typed scheduling variant with `scenario: "scheduling"`. Bind scenario, comparison ID, run ID, broker, mode and destination consistently across the index, manifests, and trace rows. Validate each record against its declared scenario before attribution. Inventory v2 keeps its existing shape and presentation. The shared reader keeps support for v1 and the archived inventory v2 bundles.

The scheduling manifest describes the empty seed, exact validated published request, normalized invocation including the scheduling selector, source and dependency identities, deadline configuration, image identities, ordered readback references, and terminal phase and result. Reconstruct wire hashes from the published request. Compare the canonical booking intent separately across slots so equivalent UTC representations can denote the same scheduling intent. Each trial's initial and replacement deliveries must carry matching bytes.

## Booking and causal proof

- Retain the initial, checkpoint, and recovered independent observations with the existing source and phase attributes. For scheduling, the snapshot state uses `appointments`, `allocations`, `receipts`, `results`, and `conflicts`. Validate fields and relationships against the [data model](../data-model.md).
- Require exactly one accepted publication, an original delivery, the committed checkpoint while its worker is paused, confirmed worker exit, and an attributed replacement delivery after exit. RabbitMQ uses its redelivery flag and the run queue. JetStream uses the same stream sequence and durable consumer with delivery counts one and two. A verified slot includes a recorded replacement acknowledgment attempt. Record broker confirmation separately and report it as unknown when unavailable.
- Grade the appointment, four typed resource rows, observed return and durable result independently where attributable. Missing required proof keeps the slot and comparison incomplete and preserves independently demonstrated contradictions. A different observed booking or allocation under complete matched proof fails verification. A refused or inconsistent return is a separate observable contradiction when attributable.
- An intentionally incomplete capture has one protected JetStream scheduling slot with a deliberately missing checkpoint and three intentionally unstarted slots. Retain observed events even when the checkpoint and recovery readbacks are unavailable. Replay must identify the checkpoint gap and leave the final effect unknown.

## Source and offline integrity

Bind the exact loaded scheduling fixture bytes to the allowlisted `scenarios/scheduling.json` blob at the recorded clean revision. A missing or mismatched blob in a clean checkout produces diagnostic evidence and leaves the four normal trials unstarted. Keep the source drift checks around fixture load, trials, and index publication. A dirty or unknown checkout cannot claim committed provenance. Carry the actual source and fixture identity into both complete and incomplete bundles. The test-only capture uses the same source and fixture checks whenever it claims committed provenance.

Reuse the existing contained regular-file, byte bound, duplicate-key and digest checks. Keep export scratch paths and credentials private. Publish the index only once the referenced artifacts are finalized. Offline review recomputes the verdict and checks the recorded summary, without requiring an optional NATS client, access to a source checkout, or running services. Preserve independently verified slots if another cannot be read or attributed. See the [existing v2 evidence contract](../../002-compare-broker-recovery/contracts/comparison-evidence.md).

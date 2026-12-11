# Contract · Four-run comparison evidence

[Data model](../data-model.md) · [CLI contract](runner-cli.md)

## Format and artifact identity

- v2 retains the `comparison.json` entry point. The index records `schema_version: 2`, `scenario: "inventory"`, comparison ID, fault, fixture digest, source identity, verdict, reason, report reference, and a four-slot table keyed first by broker (`rabbitmq`, `jetstream`) and then by mode (`naive`, `protected`). Each required slot carries its run reference when started, status, gaps, and observed contradictions. Unstarted slots record the reason.
- Each trial manifest records its broker, mode, run ID, comparison ID, source revision and state, dependency and image identities, run destination, normalized reproducible invocation, effective deadlines, observed readback references and status. Report, manifest and trace references are relative to the comparison root and include SHA-256. Use separate broker/mode trial paths.
- Claim the export without overwriting prior evidence. Write completed artifact references before finalizing the index. An interrupted export without a valid index is unavailable for verification.
- Each JSON Lines observation carries version, scenario, comparison ID, run ID, broker, mode, sequence, UTC observation time, monotonic elapsed time, event type, and typed details. Changes to potentially untrusted inputs must fail closed before their values can alter attribution. Existing commands and retained bundles use the v1 writer and reader. For legacy commands running in the comparison profile, project the original v1 RabbitMQ, PostgreSQL and dependency fields.

## Causal proof

| Observation | Required evidence |
| --- | --- |
| Initial independent readback | Observe the correct item at stock 10 with zero reservations in the trial's fresh PostgreSQL namespace before publication. Bind that readback to the slot and canonical fixture. |
| Publisher attempt and acceptance | One recorded call, matching event and operation IDs, matching destination and accepted outcome. RabbitMQ uses mandatory routed confirmation with returned messages excluded. JetStream uses PubAck from the expected stream, a positive stream sequence and an absent or false duplicate indicator. A second attempt is incomplete even if the broker suppresses it. |
| First delivery, commit and checkpoint | Original body digest and request identity, first worker identity, native first-delivery facts, outer commit, and a named checkpoint with an independent readback while the worker is parked. The first delivery remains unacknowledged through the confirmed exit. |
| Forced exit and replacement | Confirmed first worker exit with a distinct replacement attaching to the same context. RabbitMQ uses broker redelivery metadata and its original run queue. JetStream uses the original stream, same named consumer, matching publication stream sequence, and delivery count 2 following count 1. Consumer sequence may advance. |
| Replacement result and acknowledgment | Record the replay or naïve application result and the replacement client's acknowledgment call for that delivery in order. Record the broker receipt separately when observed. Timeout of optional confirmation leaves broker receipt unknown. Any additional observed delivery before trial cleanup is a proof gap. |
| After-recovery readback | Separate, phase-labelled committed stock and reservation rows, including the original record and returned protected result ID. Final counts alone cannot establish causality or identity. |

Compare canonical fixture and request semantics across slots. Require distinct run IDs, a matching fault and application identity, the same owned project, and the same qualified PostgreSQL identity and common dependency identity. Compare relevant service evidence across modes for each broker. Store the distinct broker builds and native deadlines without equating their redelivery or acknowledgment semantics. Keep credentials, external host paths, personal data and raw environment values out of exports.

## Verdict and offline integrity

- Validate the index version and exact slot matrix before attributing any observation. Reject duplicate keys and unsafe, symlinked, special, oversized, or digest-mismatched artifact references before interpreting them. Under a valid index, check each slot's identities, distinct namespace, phase order, broker-native redelivery, attempts, and independent readbacks. Isolate a bad slot and retain independently verified facts from valid slots.
- Assess proof availability and matching independently from business values. A typed readback with a wrong stock value or empty reservation set can be a fully observed contradiction when independently attributable and supported by the matched causal chain. Missing or unmatched proof makes the aggregate incomplete. Preserve independently supported contradictions from other slots and show the missing outcome as unknown. With complete matched proof, any contradiction makes the aggregate failed and agreement in all four slots makes it verified.
- Recompute verdicts from the validated observations in the offline reader and clearly label the result as recorded replay. Treat saved verdicts and rendered reports as output to verify against the observations. An inconsistent saved summary is an integrity gap. Legacy v1 replay and service-free operation are regressions. A complete historical record keeps its original revision. A dirty or unknown source state is diagnostic for qualification.

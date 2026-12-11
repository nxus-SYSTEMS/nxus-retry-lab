# Feature Specification · Retry Lab Broker Comparison

**Feature Branch** · `retry-lab-broker-comparison`  
**Created** · 2026-12-10  
**Status** · Draft  
**Input** · Compare RabbitMQ and JetStream at the same crash point and verify the same committed business outcome.

The comparison lets readers see what the two brokers delivered and what the inventory application committed after a worker stops. The four runs reuse the verified inventory example from [the earlier specification](../001-retry-recovery-lab/spec.md) and [retained Alpha evidence](../../evidence/qualification/convergence-verification.json).

## Clarifications

### Session 2026-12-10

- Q: When should the scheduling scenario be compared across both brokers? → A: Run inventory on RabbitMQ and JetStream in this increment. In the following increment, add JetStream scheduling and compare both brokers on the same booking, with the original appointment and its resource allocations preserved after replay.

## User Scenarios & Testing

### User Story 1 — Verify protected recovery across both brokers (P1)

**Origin and Persona.** Supplied comparison goal, using the existing inventory story. Integration engineer Persona pending.

As an integration engineer, I can run the same reservation and crash on RabbitMQ and JetStream and check the original committed result on each, so I can explain what the application preserves when the broker redelivers a request.

**Why this priority.** The protected comparison is the smallest proof that the business outcome survives the same crash across both brokers.

**Independent test.** Run one protected trial per broker with ten units and one request for a one-unit reservation. Observe the committed stock and reservation before stopping the first worker, then check the replacement delivery, returned result, and final committed state.

**Acceptance scenarios**

1. **AC-01 · Shared failure boundary.** Given a fresh protected trial on each broker, when the worker commits the reservation and reaches the checkpoint before attempting to acknowledge the delivery, then the lab witnesses that checkpoint, independently reads stock 9 and one committed reservation, and confirms the worker stopped at that boundary.
2. **AC-02 · Compare the protected result.** Given the confirmed exit, when a replacement worker receives the same request through an observed redelivery in its original trial, then each broker's trial shows one publisher attempt with broker acceptance and two observed deliveries of that request. Independent readback still shows stock 9 and the same one-unit reservation. The replacement returns that trial's original reservation ID.

### User Story 2 — Show the duplicate effect in the control (P2)

**Origin and Persona.** Inferred comparison control from the earlier inventory negative control. Application engineer Persona pending.

As an application engineer, I can run the same crash with replay protection off on each broker, so I can explain why redelivery can yield a second reservation.

**Why this priority.** A matched control shows whether replay protection accounts for the change in business results.

**Independent test.** Run the two naïve trials using the same seed, request, and failure boundary as the protected trials. Verify both deliveries and compare the checkpoint and final reservation records.

**Acceptance scenarios**

1. **AC-03 · Compare the duplicate effect.** Given a fresh naïve trial on each broker, when the original unacknowledged request is redelivered after the witnessed crash without another publish, then each independent readback shows stock falling from 9 at the checkpoint to 8 after recovery. The final state has two distinct one-unit reservations for the same intent, including the original.
2. **AC-04 · Read the four-run comparison.** Given evidence for both brokers and both modes, when an engineer reviews the comparison, then they can identify the matched conditions, compare the outcomes within each mode, and see which broker-specific observations support each redelivery.

### User Story 3 — Reproduce or review the comparison (P2)

**Origin and Persona.** Inferred follow-on to the earlier evidence and reproduction story. Reviewer or demo producer Persona pending. Support/Admin Persona mapping and recovery validation remain pending.

As a reviewer, I can reproduce the comparison in a fresh local copy or review its retained evidence after teardown, so I can judge what happened and recognize when a run lacks proof.

**Why this priority.** Reviewers need enough evidence to distinguish a complete comparison from an interrupted or mismatched trial.

**Independent test.** Follow the documented local procedure from a clean checkout. Verify the four-run comparison after stopping its owned services. Review a separate real trial that ends without a required observation.

**Acceptance scenarios**

1. **AC-05 · Review after teardown.** Given a complete comparison, when the reviewer stops the owned trial resources and opens the retained evidence, then the offline review shows the observed publication, checkpoint, worker exit, redelivery, replacement acknowledgment attempt, and independent initial, checkpoint, and final records for all four runs. It records any observed acknowledgment confirmation separately.
2. **AC-06 · Classify incomplete evidence.** Given a real trial that ends without a witnessed checkpoint, a matching broker redelivery, or an independent readback, when the reviewer opens the retained evidence, then it identifies the missing observation, classifies the trial as incomplete, and leaves the outcome for the missing proof unknown while preserving independently established observations.
3. **AC-07 · Classify an observed contradiction.** Given that all four trials have matching experimental inputs and their required observations, when an independently read business result differs from the expected result for its mode, then the comparison reports a failed verification and identifies the differing result.
4. **AC-08 · Reproduce and clean up.** Given a clean checkout and the documented prerequisites, when a reviewer starts a new comparison and later resets its owned resources, then the new results remain independently reviewable, retained evidence stays intact, and the reset affects only the named trial resources.

### Edge Cases

- A missed checkpoint, an unconfirmed worker exit, or an inability to link the replacement delivery to the original request makes the controlled trial incomplete. A suppressed duplicate publish still counts as a publisher attempt.
- An observed early replacement, extra delivery, or second publish attempt makes the trial incomplete. Preserve the observed sequence for inspection.
- A broker's record of accepting a publish or acknowledging a delivery cannot establish the committed inventory effect. A missing replacement acknowledgment attempt makes the trial incomplete. Missing broker confirmation alone leaves confirmation unknown.
- Differences in seeds, protection modes, tested failure boundaries, or run identities that prevent a matched comparison leave the comparison incomplete even when some individual results are readable.
- A known difference in the initial stock or starting reservations makes the trial unmatched. A wrong stock value or missing original reservation in a valid checkpoint or final readback is a contradiction when the trial matches and the causal proof is complete.

## Requirements

### Functional Requirements

- **FR-001 — Matched local comparison**: The lab MUST run RabbitMQ and JetStream in both protected and naïve modes with the same synthetic seed, one-unit request, business rules, and failure boundary. Each trial uses fresh isolated state. An independent read before publishing confirms ten units of the same item and zero reservations in that trial. **Verification** · AC-01–AC-04.
- **FR-002 — Witness the crash boundary**: Each trial MUST capture the completed business commit, an independent read while the first worker is at the checkpoint, and the worker's confirmed exit before any acknowledgment attempt for that delivery. **Verification** · AC-01, AC-03, AC-06.
- **FR-003 — Establish genuine redelivery**: A verified trial MUST show exactly one publisher attempt with broker acceptance and one original delivery followed by a broker-observed redelivery of the unchanged request after the worker exits. The replacement MUST operate on the original trial's delivery context and committed state. Event and operation identities MUST match within each trial. **Verification** · AC-02, AC-03, AC-06.
- **FR-004 — Preserve the protected business result**: In both protected trials, stock MUST remain 9 across recovery and independent readback MUST show exactly one one-unit reservation. The returned reservation MUST match the original committed reservation in that trial. **Verification** · AC-02, AC-07.
- **FR-005 — Demonstrate the duplicate effect**: In both naïve trials, independent readback MUST show stock 9 and one reservation at the checkpoint, then stock 8 and exactly two distinct one-unit reservations for the same intent after recovery. The original reservation MUST still be present. **Verification** · AC-03, AC-07.
- **FR-006 — Distinguish delivery from business effects**: The comparison MUST show the observed publications, deliveries, and committed effects separately. It MUST identify the broker-specific evidence for redelivery and record the replacement worker's acknowledgment attempt after it processes the replay. It MUST distinguish the attempt from any observed broker confirmation, which may remain unknown. **Verification** · AC-04, AC-05.
- **FR-007 — Classify evidence**: The overall comparison MUST be incomplete when any required proof is missing, unverifiable, or unmatched. It MUST still report any independently established contradictions in observed trials. When all four trials are matched and all required observations are present, the overall comparison MUST be failed if any committed result contradicts its expected outcome and verified if every result agrees. **Verification** · AC-04–AC-07.
- **FR-008 — Reproduce and review offline**: A reviewer MUST be able to reproduce the comparison from a clean checkout with documented local prerequisites and inspect one retained complete comparison and one real incomplete trial with the services stopped. Records MUST identify their source revision, run, broker, protection mode, synthetic fixture, and checkpoint. Recorded review MUST identify itself as replay of evidence from the original runs. **Verification** · AC-05, AC-06, AC-08.
- **FR-009 — Keep the experiment local and bounded**: Trials MUST use only synthetic data and disposable project-owned resources. Waits MUST be bounded and timeouts MUST identify the affected phase. Reset MUST preserve evidence and affect only the named trial resources. Evidence MUST exclude credentials, private machine paths, and personal data. **Verification** · AC-06, AC-08.

### Key Entities

- **Comparison** · The four trials covering two brokers and two protection modes, with the shared fixture and failure checkpoint.
- **Trial** · One isolated worker-failure experiment with its own run identity, delivery observations, and committed state.
- **Reservation intent** · A request to reserve one unit, with stable event and operation identities across deliveries within a trial.
- **Committed result** · The independently observed stock and reservation records. The original reservation ID is evaluated within its own trial.
- **Evidence record** · The checkpoint, exit, delivery, acknowledgment and readback observations, with source provenance and verification status.

## Success Criteria

### Measurable Outcomes

- **SC-001** · All four required trials show one publisher attempt with broker acceptance and two observed deliveries of the same request, with a witnessed commit-before-acknowledgment checkpoint, a confirmed worker exit, and matching redelivery after exit. Each replacement's acknowledgment attempt is recorded.
- **SC-002** · In both protected trials, independent readback shows stock 9 and one one-unit reservation before and after recovery. Both replacements return their original reservation ID.
- **SC-003** · In both naïve trials, independent readback shows stock 9 and one reservation at the checkpoint and stock 8 with exactly two distinct one-unit reservations after recovery.
- **SC-004** · A reviewer can reproduce all four trials and verify their observations after teardown. A separate real incomplete trial is reported as incomplete with a specific missing observation and no inferred outcome. A comparison with complete matched evidence and a wrong committed result is reported as failed. A comparison with both missing proof and a demonstrated contradiction remains incomplete overall and identifies the contradiction.
- **SC-005** · The reviewer can trace the reported publication, delivery, and reservation counts to observations for each trial. Reset leaves the retained evidence and any out-of-scope resources available.

## Assumptions

- Inventory is the shared scenario for this increment. The following increment will add JetStream scheduling to the [existing RabbitMQ scheduling example](../../evidence/scheduling/report.md). Its comparison will check that replay preserves the original appointment and its resource allocations. Other failure windows, a user interface, and comparative throughput or latency claims are outside this increment.
- The four trials use the same application and business conditions. Each broker may express redelivery and acknowledgment through different native observations. Comparable recovery depends on the causal sequence and committed results. See [RabbitMQ acknowledgments and requeueing](https://www.rabbitmq.com/docs/confirms#when-consumers-fail-or-lose-connection-automatic-requeueing) and [JetStream delivery and acknowledgment](https://docs.nats.io/learn/jetstream/delivery-and-acknowledgment).
- Trials use one invented item, identical starting stock and request semantics, and an independent record of committed state. Reservation IDs may differ across isolated trials.
- This draft uses **Retry Lab Broker Comparison** as the working name. The published [`v0.1.0-alpha` tag](https://github.com/nxus-SYSTEMS/nxus-retry-lab/tree/v0.1.0-alpha) identifies the earlier verified milestone. A release version can be selected when this increment has its own evidence.

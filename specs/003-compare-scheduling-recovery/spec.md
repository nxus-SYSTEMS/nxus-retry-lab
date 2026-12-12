# Feature Specification · Cross-broker scheduling recovery

- **Feature branch** · `retry-lab-scheduling-comparison`
- **Created** · 2026-12-11
- **Status** · Draft
- **Baseline** · `b6c177c`
- **Input** · Compare RabbitMQ and JetStream on the same synthetic appointment request in naïve and protected modes.

The comparison extends the existing RabbitMQ scheduling proof. It lets a reviewer see whether both brokers deliver the same request again after a worker stops and whether each trial preserves the same committed booking outcome. The four trials use the same request, scheduling rules, and failure point. Each trial starts with its own empty booking scope. [RabbitMQ scheduling proof](../../evidence/scheduling/report.md) · [Accepted follow-on scope](../002-compare-broker-recovery/spec.md#clarifications)

## Clarifications

### Session 2026-12-11

- Q: Should scheduling acceptance require a real JetStream scheduling trial with a deliberately missing checkpoint, retained for offline review after reset? → A: Require one real incomplete JetStream scheduling trial with the checkpoint observation deliberately withheld. Retain its evidence and replay it offline after scoped reset.

## User Scenarios & Testing

### User Story 1 · Verify protected booking recovery (P1)

**Origin and Persona.** Supplied four-trial brief and Alpha scheduling case A07. Scheduling engineer Persona pending.

As a scheduling engineer, I can compare protected recovery on both brokers so I can show that a delivery retry returns the original booking without allocating any resource again.

**Why this priority.** A retry can return a successful booking even when the first worker stopped before acknowledging its delivery. The booking and all its allocations must survive together.

**Independent test.** Run the protected trial once on each broker. Compare the booking and allocations observed while the original worker is paused after commit with the records after recovery.

1. **AC-01 · Same failure boundary.** Given a fresh trial with the shared fixture, an independent read before publication shows no appointments or allocations. After one accepted publication, the worker commits and pauses before acknowledging the original delivery. A second independent read shows one appointment with exactly four allocations. The comparison confirms the original worker stopped before any acknowledgment attempt for that delivery.
2. **AC-02 · Same booking after protected replay.** Given a confirmed original worker exit in each protected trial, when the broker redelivers the unchanged request to a replacement worker, then independent readback shows the original appointment and its original four allocations. The replacement returns the appointment ID committed in that trial. The evidence records one publication and the two attributed deliveries.

### User Story 2 · Set the naïve control alongside protected recovery (P2)

**Origin and Persona.** Supplied four-trial brief and Alpha A07 control. Application engineer Persona pending.

As an application engineer, I can compare the modes while capacity rules stay in force so I can explain why an unchanged request can return a conflict during naïve replay even though the booking already exists.

**Why this priority.** The control shows how replay protection changes the returned result while both modes retain the same committed booking and respect resource capacity.

**Independent test.** Run the two naïve trials at the shared checkpoint. Check the replay result and compare the committed booking and allocations with the records observed before the original worker stopped.

1. **AC-03 · Same capacity conflict on both brokers.** Given the original booking committed in each naïve trial, when a replacement processes the broker's matching redelivery, then it returns `resource_conflict`. Independent readback shows exactly the same appointment and four allocations. The replay adds zero bookings and zero allocations.
2. **AC-04 · Read the matched comparison.** Given evidence for all four trials, when an engineer opens the comparison, then they can identify each broker and mode, the shared booking inputs and failure point, each trial's returned result and committed records, and the broker observations that establish redelivery. Each verified trial records the replacement's acknowledgment attempt separately from broker confirmation. When confirmation is unavailable, it is reported as unknown.
3. **AC-05 · Preserve the existing scheduling controls.** Given the established RabbitMQ controls, when they are exercised on the updated lab, then a genuinely competing booking leaves one winner and no allocations from the loser, a valid adjacent slot can be booked, and a changed slot under a reused operation ID produces an identity conflict, preserves the original appointment and all original allocations, and adds no appointment or allocations for the changed slot. [Alpha A08 and A09](../001-retry-recovery-lab/spec.md#user-story-3--distinguish-booking-replay-from-resource-contention-p2)

### User Story 3 · Reproduce and review the result (P3)

**Origin and Persona.** Supplied evidence and reset needs from the four-trial brief. Reviewer or demo producer Persona pending.

As a reviewer, I can reproduce the comparison locally or verify its recorded evidence after teardown so I can tell which outcomes the evidence establishes.

**Why this priority.** The proof needs to stand on its own when the services have stopped or when a trial lacks a required observation.

**Independent test.** Follow the documented workflow from a clean checkout, reset the owned project by exact name, and open the retained comparison offline. Separately run one real JetStream scheduling trial with the checkpoint observation deliberately withheld. Retain its evidence, reset its owned project, and replay it offline. Review a separate case with a demonstrated contradiction.

1. **AC-06 · Review after reset.** Given a completed comparison, when the reviewer resets the confirmed project and opens the evidence without broker or booking services, then the review recomputes the recorded verdict and labels the result as replay. The export and resources outside the named project remain available.
2. **AC-07 · Diagnose missing or contradictory evidence.** Given retained evidence from one real JetStream scheduling trial with the checkpoint observation deliberately withheld, when the reviewer resets its owned project and replays the evidence offline, then the review identifies the missing checkpoint, classifies the comparison as incomplete, and leaves the affected outcome unknown while retaining independently established observations. Other missing or unmatched required observations also make the comparison incomplete. When every required observation is present and matched but a booking, allocation, or return result differs, the verdict is failed and identifies the difference.
3. **AC-08 · Preserve baseline workflows and archived review.** The existing RabbitMQ and cross-broker inventory workflows still produce their established outcomes. A reviewer can replay the archived RabbitMQ scheduling v1, inventory v1, and cross-broker inventory v2 bundles offline.

### Edge Cases

- A second publication, an early replacement, an unconfirmed original exit, or a redelivery with a different event, intent, or validated booking input invalidates the controlled trial. The comparison records the observed sequence and identifies the missing or unmatched proof.
- A missing attempt to acknowledge the replacement delivery makes that part of the proof incomplete. A missing broker confirmation leaves confirmation unknown. The booking result comes from independent committed readback.
- A demonstrably changed appointment or allocation is a contradiction when attributable to the trial. A missing, unreadable, or unattributable snapshot leaves the outcome for that proof unknown. A comparison with both a gap and a demonstrated contradiction remains incomplete and shows both.
- If a trial cannot start or a bounded wait expires, report the affected trial and phase. Preserve the evidence already recorded.
- **Support/Admin Persona pending.** The inferred recovery needs are to identify the last proven phase, confirm the exact owned project before reset, and preserve evidence for handoff. Validate those needs with the intended role when selected. [Persona placeholders](../../docs/product/personas.md) · [Existing recovery guide](../../docs/user/recovery.md)

## Requirements

### Functional Requirements

- **FR-001 — Match four isolated trials**: The lab MUST run RabbitMQ and JetStream in both naïve and protected modes with the same synthetic booking inputs, capacity rules, and crash point. Each trial MUST start from a fresh booking scope and have distinct trial evidence. **Verification** · AC-01–AC-04.
- **FR-002 — Witness commit before acknowledgment**: Each trial MUST record an independent empty-scope read before publication, one accepted publication, a completed booking commit, an independent read while the first worker is paused, and that worker's confirmed exit before an acknowledgment attempt for the original delivery. **Verification** · AC-01, AC-03, AC-07.
- **FR-003 — Attribute the retry to the original delivery**: Each verified trial MUST show the original delivery and one broker-observed redelivery after exit, with the same event, operation, and validated input in that trial. The replacement MUST use the original trial's delivery and booking scope. Each verified trial MUST record the replacement's acknowledgment attempt. The report MUST show broker confirmation separately and label it unknown when unavailable. **Verification** · AC-02–AC-04, AC-07.
- **FR-004 — Verify the preserved booking**: Independent reads at the checkpoint and after recovery MUST show the same single appointment and the same patient, provider, room, and equipment allocations at the original slot. The protected replacement MUST return its trial's original appointment ID. The naïve replacement MUST return `resource_conflict` and add zero bookings and allocations. **Verification** · AC-01–AC-04.
- **FR-005 — Classify results from evidence**: A comparison MUST be verified when all four matched trials have complete evidence and expected results, failed when complete matched evidence establishes a contradiction, and incomplete when required proof is missing or unmatched. It MUST preserve independently established observations and contradictions even when the aggregate is incomplete. **Verification** · AC-04, AC-06, AC-07.
- **FR-006 — Retain reproducible, offline evidence**: The lab MUST record the source revision, fixture identity, invocation, broker, mode, run identity, checkpoint, and references to independently observed records. A reviewer MUST be able to reproduce the comparison locally from a clean checkout and verify its retained evidence after teardown. The lab MUST also retain evidence from one separate real JetStream scheduling trial with the checkpoint observation deliberately withheld and support offline replay after scoped reset. **Verification** · AC-04, AC-06–AC-08.
- **FR-007 — Keep the lab local and scoped**: Trials MUST use invented fixtures and disposable resources owned by the named project. Waits MUST be bounded. The export MUST use a fresh output path outside the checkout. Exact-name reset MUST preserve the export and leave unrelated resources available. Evidence MUST omit credentials, personal data, and private machine paths. **Verification** · AC-06, AC-07.
- **FR-008 — Preserve baseline behavior**: Existing inventory workflows MUST keep their outcomes. Offline review of archived RabbitMQ scheduling v1, inventory v1, and cross-broker inventory v2 evidence MUST remain usable. The established RabbitMQ contention, adjacent-slot, and changed-intent scheduling cases MUST keep their outcomes. **Verification** · AC-05, AC-08.

### Key Entities

- **Scheduling comparison** · The four trials, one shared booking fixture and crash point, and an evidence-based verdict.
- **Trial** · One broker and mode with an isolated booking scope, a published request, worker exit, and attributed replacement delivery.
- **Booking intent** · An invented request with an event and operation identity, patient, provider, location, required room and equipment, and a fixed UTC slot.
- **Committed appointment and allocations** · The original appointment and its four capacity records, checked independently before exit and after recovery.
- **Evidence record** · The source-bound observations, readback references, and verification status for a trial or the comparison.

## Success Criteria

### Measurable Outcomes

- **SC-001** · A complete comparison contains four distinct trials. Each records an independent empty-scope read before publication, one accepted publication, one original delivery, the witnessed commit-before-acknowledgment checkpoint and confirmed exit, one matching replacement delivery, and the replacement's acknowledgment attempt.
- **SC-002** · Both protected trials return their own original appointment ID. Both naïve trials return a resource conflict. All four independently show exactly one original appointment and its four unchanged allocations after recovery.
- **SC-003** · The reviewer can trace each of the four trial verdicts and the aggregate verdict to delivery and committed-record observations. Complete evidence with a demonstrated contradiction yields a failed verdict. After scoped reset, offline replay of the separate real incomplete scheduling trial identifies the missing checkpoint, reports an incomplete verdict, and leaves the affected outcome unknown. A comparison with missing proof keeps any independently demonstrated contradiction visible.
- **SC-004** · The clean-checkout flow yields a complete comparison whose verdict can be reproduced after exact-name reset with the lab's services stopped. The export and out-of-scope resources remain available.
- **SC-005** · The established competing, adjacent-slot and changed-intent scheduling cases and existing inventory workflows continue to pass. Archived RabbitMQ scheduling v1, inventory v1, and cross-broker inventory v2 replay continue to reproduce their verdicts offline.

## Assumptions

- The fixture is the existing synthetic A07 booking with one fixed, aligned, half-open UTC slot and four allocations. Compare identity within a trial. Separate trials may assign different appointment IDs.
- This round covers the shared A07-style crash and replay. A08–A09 remain RabbitMQ regressions. Broader cross-broker scheduling controls, additional crash windows, and producer recovery belong to later scope decisions.
- The comparison describes observed recovery and business effects. Broker throughput or latency comparisons and human acceptance are outside the technical trial result.
- **Deferred capability (Option B).** Add a standalone synthetic scheduling evidence test for missing-proof handling that runs without broker or booking services. Pair it with the retained real inventory capture as the live example for that exercise. [Incomplete inventory capture](../../evidence/broker-comparison/phase-9/incomplete/report.md)

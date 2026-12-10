# Feature Specification: nxus-retry-lab Alpha

**Feature directory** · `specs/001-retry-recovery-lab`  
**Created** · 2026-12-10  
**Status** · Draft for review  
**Input** · The five local documents indexed in the [RFP](../../docs/product/RFP/README.md).

## Clarifications

### Session 2026-12-10

- Q: When a request reuses an ID with changed details, should the lab record the conflict and keep processing other requests, or stop the run for review? → A: Record the conflict, end processing for that request, and continue with other requests.

## User Scenarios & Testing

The lab helps engineers see what happens when a worker commits a business change and then dies before acknowledging the message. An inventory comparison is the first proof. Synthetic scheduling is a second required Alpha comparison using the same runner and evidence format. The outcomes below are expectations for future acceptance runs.

The four story IDs and user roles come from the [project brief](../../docs/product/RFP/source/01-project-brief.md). Each story is in the supplied Alpha scope. The role labels are pending Persona mappings, with no named revision pinned. Priority sets the order of the proof and retains all four stories in Alpha. The case IDs and expected results come from the [acceptance scenarios](../../docs/product/RFP/source/03-acceptance-scenarios.md).

### User Story 1 — Reproduce a committed change before acknowledgment (P1)

**ST-01 · Supplied · Integration engineer Persona pending.** As an integration engineer, I can reproduce a crash after a real commit and compare the delivery trace with independently read business records so I can explain why a second delivery can result in a different number of business effects.

**Why this priority.** The inventory comparison is the first standalone proof of the crash window and the effect of replay protection.

**Independent test.** Compare both modes from separate fresh runs with ten units and one request to reserve one unit. In each case, a real isolated worker reaches the named post-commit, pre-acknowledgment checkpoint before it is stopped. Confirm exit and restart on the same queue and store. Observe a broker-marked redelivery with the original event and operation identities and no intervening publish. Use a separate connection to read the committed records at the checkpoint and after recovery.

**Acceptance scenarios**

- **A01 — Inventory negative control.** Given the naïve run, when the original unacknowledged message is redelivered after the verified crash, then committed stock goes from 9 at the checkpoint to 8 after recovery. Two distinct reservations correspond to the one business intent, and the trace shows two actual deliveries from one publish.
- **A02 — Protected inventory replay.** Given the same fixture and failure in protected mode, when the message is redelivered, then committed stock is 9 at the checkpoint and remains 9 after recovery. One receipt, one durable reservation and one operation result exist, and replay returns the original reservation ID.

### User Story 2 — Distinguish replay, changed input, and new intent (P1)

**ST-02 · Supplied · Application engineer Persona pending.** As an application engineer, I can recover the result of the original operation and distinguish a changed request under a reused identifier from a genuinely new request.

**Why this priority.** The first proof needs to show that protection does not suppress valid new operations or leave partial state under failure or concurrent delivery.

**Independent test.** Use the protected inventory fixture and observe independent committed results for a new intent, two identity conflicts, an interrupted transaction, and a real concurrent race.

**Acceptance scenarios**

- **A03 — Distinct intent, same items.** Given the recovered protected reservation from A02, when the same item and quantity are requested with new event and operation IDs and no injected failure, then stock reaches 8 and the two intended reservations have distinct IDs.
- **A04 — Changed payload under a reused ID.** Given a committed protected request, when a new event reuses its operation ID with a changed quantity, and in a separate run a reused event ID carries changed validated content and a fresh operation ID, then each request reports a terminal identity conflict attributed to the reused key. The original result and reservation remain, and the conflicting request causes no further mutation or retry. A subsequent valid request with fresh event and operation IDs is processed in the same run.
- **A05 — Rollback and restart.** Given a protected worker whose named checkpoint confirms the receipt, operation result, and reservation writes have been made inside an open transaction, when that worker is stopped before commit and an independent reader checks the state before restart, then stock is 10 and there is no received-event record, operation result, or reservation. After restart and broker-marked redelivery of the unchanged original message without a new publish, the run has one receipt, one durable operation result, one reservation, and stock 9.
- **A06 — Same intent in a real race.** Given two independent workers with different event IDs for one operation and equivalent payloads, when both reach the synchronization checkpoint before competing to commit, then both receive the same application result. Stock is 9, one reservation and one operation result are durable, and both event receipts refer to that result.

### User Story 3 — Distinguish booking replay from resource contention (P2)

**ST-03 · Supplied · Scheduling engineer Persona pending.** As a scheduling engineer, I can distinguish a recovered booking from a different booking that competes for a capacity-one resource.

**Why this priority.** Scheduling tests whether the same retry protection preserves both the original successful result and ordinary capacity rules in a different scenario.

**Independent test.** Run the synthetic scheduling fixture in its own namespace. Compare both modes at the real crash checkpoint and test separately synchronized bookings that compete for each resource.

**Acceptance scenarios**

- **A07 — Scheduling replay.** Given an invented appointment for an aligned UTC slot using a provider, room, and equipment, when the verified post-commit, pre-acknowledgment crash is repeated in each mode, then the original appointment and its allocations remain the only committed booking in both runs. The naïve replay reports `resource_conflict`. The protected replay returns the original successful appointment ID with no new allocation.
- **A08 — Actual scheduling contention.** Given pairs of distinct operations, when bookings race for the same slot while sharing just the patient, provider, room, or equipment in separate cases, then each race results in one success, one resource conflict, and zero allocations from the losing booking. Apply the same expectation to one provider at two locations. An otherwise valid adjacent half-open slot succeeds. Each resource test varies one contention input at a time.
- **A09 — Changed slot under a reused operation ID.** Given a successful booking, when a fresh event ID reuses its operation ID for a different available slot, then the run reports an operation identity conflict and preserves the original appointment and allocations. It creates no appointment or allocation for the changed slot.

### User Story 4 — Rerun the proof or review its recorded evidence (P3)

**ST-04 · Supplied · Reviewer or demo producer Persona pending.** As a reviewer or demo producer, I can rerun the comparison or inspect a captured trace and identify which outcomes were observed, replayed from a record, or presented as illustrations.

**Why this priority.** Reproducible evidence makes the lab useful to people who were absent from the run and lets a producer describe only what the recorded proof supports.

**Independent test.** Have a reviewer follow the local start, run, and reset instructions from a clean checkout. Using the retained evidence, independently check the comparison without starting services and inspect a separate incomplete run.

**Acceptance scenarios**

- **A10 — Fresh-checkout evidence.** Given a documented run and a separate attempt missing the fault checkpoint or real redelivery, when a reviewer reruns the former and inspects both traces offline, then the successful comparison documents the actual checkpoint, worker exit and restart, broker redelivery, independent before-and-after reads, and assumptions. The separate attempt is an actual local harness run and the standalone report identifies it as incomplete. Retained evidence excludes credentials and private data.
- **Producer handoff — Supplied.** Given a verified inventory trace, when the producer prepares the first handoff, then each evidence-backed scene resolves to the source revision, run, scenario, and trace event or ledger query. Add scheduling scenes after A07–A09 have been verified. The handoff includes the materials in FR-011.

### Edge Cases

- A changed semantic field under a reused ID is a terminal conflict. A redelivery flag, harness timestamp, or display field cannot by itself make the payload different.
- A process can stop before commit or after commit but before acknowledgment. The run must distinguish the two using committed records and observed checkpoint and delivery events.
- Readiness or fault checkpoint timeouts, an absent redelivery, a mismatched delivery identity, a partial allocation, or missing required evidence produce a failed or incomplete result. A successful process exit alone is insufficient.
- An acknowledgment attempt identifies what the client attempted. Any broker confirmation claim needs a separate observation. An absent observation leaves the state unknown.
- **Support/Admin Persona mapping pending · Inferred from the Stage 0 story seed and A10.** Confirm with the eventual Support/Admin Persona whether the trace, failure diagnosis, and scoped reset instructions are sufficient to recover an incomplete run. This validation is deferred within the current scope. [Persona placeholders](../../docs/product/personas.md) · [Story background](../../docs/product/user-stories.md)

## Requirements

### Functional Requirements

- **FR-001 — Comparable local runs**: The lab MUST expose one headless local runner for inventory and scheduling in naïve and protected modes. A comparison uses the same synthetic fixture, transport, business constraints, and failure schedule across modes, with separate namespaces. Both scenarios share the message and evidence contracts. A future transport must be able to represent publish, receive, and acknowledge according to its actual capabilities. **Source** · R1 and the build brief. **Verification** · A01, A02, A07, A10.
- **FR-002 — Event and operation identity**: The lab MUST use a versioned message that carries run, scenario, immutable event ID, logical operation ID, operation type, and validated typed payload. Event identity is scoped to logical consumer and run. Operation identity is scoped to run and operation type. A redelivery preserves both IDs. A new event for the same operation preserves the operation ID. **Source** · R2. **Verification** · A01–A04, A06, A09.
- **FR-003 — Classify requests before applying another effect**: The protected path MUST compare validated semantic fields, excluding receive count, harness-added timestamps, and display metadata. It MUST record changed semantics under a reused identity as a terminal conflict, end processing for the conflicting request without another effect or retry, and allow other requests to proceed in the same run. Equivalent content under intentionally distinct operation IDs stays eligible for normal business processing. **Source** · R2–R3. **Verification** · A03, A04, A06, A08, A09.
- **FR-004 — Atomic protected effects and stable results**: Protected processing MUST record the received event, stable operation result, and any business change as one durable transaction before acknowledgment. The committed store MUST enforce uniqueness when workers race. An equivalent replay returns the original application result and may record a separate delivery disposition. Interruption before commit leaves no partial effect or result. **Source** · R3. **Verification** · A02, A04–A07, A09.
- **FR-005 — Observe an actual crash and redelivery**: The lab MUST use durable messaging and observe confirmation of a persistent publish, with explicit worker acknowledgment. It MUST witness the named post-commit, pre-acknowledgment checkpoint, stop the isolated worker, confirm exit, restart on the same queue and store, and observe the original message marked as redelivered by the broker without a second publish. An independent connection MUST read the durable effects. Readiness and checkpoint waits MUST be bounded. **Source** · R4 and the build brief. **Verification** · A01, A02, A05, A07, A10.
- **FR-006 — Inventory comparison**: For the one-unit request against ten synthetic units, the naïve redelivery MUST demonstrate two reservations and final stock 8. The protected redelivery MUST leave one reservation and stock 9 and return the original reservation ID. **Source** · Project brief and R1–R4. **Verification** · A01, A02.
- **FR-007 — Atomic scheduling capacity**: A booking MUST reserve an invented patient's time and all required resources together in one fixed, aligned, half-open UTC slot. Every capacity-one resource retains its identity across locations. Both modes MUST preserve capacity under real contention and leave zero allocations from the losing booking. Protected replay MUST return the original booking result. **Source** · R5. **Verification** · A07–A09.
- **FR-008 — Evidence and provenance**: The lab MUST produce versioned JSON Lines observations and a concise comparison report that a standalone reader can inspect offline. They MUST identify scenario and mode, fixture digest, source revision, dependency and service-image identities, reproducible invocation, worker exit and restart, publish and acknowledgment observations, and independent before-and-after readback. The report MUST distinguish expected outcomes, live observations, and offline replay. It MUST label a scenario verified only when the required observations were recorded. **Source** · R6. **Verification** · A01, A02, A07, A10.
- **FR-009 — Fail closed on insufficient evidence**: The report MUST classify an unwitnessed checkpoint, missing or mismatched redelivery, incomplete readback, or partial allocation as failed or incomplete. Expected fixture values, client acknowledgment attempts, and missing telemetry cannot substitute for required observations or determine the committed outcome. **Source** · R4, R6, and the build brief. **Verification** · A05, A08, A10.
- **FR-010 — Safe and repeatable execution**: The lab MUST use only invented fixtures and identifiers, including no patient demographics. Runs and reset MUST stay within task-owned disposable local services, queues, and stores. Evidence MUST exclude credentials, personal data and raw environment dumps. A clean checkout MUST suffice with the declared prerequisites and local start, run, and reset instructions, with fresh run outputs isolated from retained evidence, without factory files, private notes, models, nxusKit, cloud credentials, or external systems. Keep one verified comparison trace per proven scenario. **Source** · R7, project brief, and build brief. **Verification** · A01–A10, including clean-checkout reproduction and evidence inspection in A10.
- **FR-011 — Evidence-linked producer package**: The package MUST include a 3–4 minute script and captions, shot list and screen cues, an editable architecture diagram with text equivalent, an observed timeline, before-and-after record stills, exact start, run, reset, and capture instructions, and a scene-to-evidence manifest. Each scene MUST be labeled live execution, recorded replay, or illustration. Screenshots and exports MUST use synthetic assets and omit credentials, shell history, and private paths. **Source** · Video production brief. **Verification** · ST-04 producer handoff and A10 evidence inspection.

**Scope boundary.** Alpha covers local instructional proof of committed business outcomes under the tested failures. Cross-broker comparisons, analytics stores, user interfaces, hosted services, models, external side effects, variable-duration scheduling, live healthcare integration, and video recording or publication are outside Alpha. Production readiness, exactly-once delivery, and safe retry of third-party writes are outside the proof.

### Key Entities

- **Run.** An isolated execution with its own identity, scenario, mode, deterministic fixture, and failure schedule.
- **Event and operation.** An event identifies one immutable message. An operation identifies the business intent, which may arrive through multiple events.
- **Application result and delivery disposition.** The stable outcome of a business operation and the separate observation of how a particular delivery was handled.
- **Reservation and appointment.** Committed effects used to verify inventory quantity or a booking and its capacity allocations.
- **Observation and comparison.** Evidence of what happened in a run and a paired account of the independently verified results.
- **Producer scene.** A presentation unit whose classification and evidence reference identify what was observed or illustrated.

## Success Criteria

### Measurable Outcomes

- **SC-001 — Duplicate effect is visible.** In both inventory runs a reviewer can trace two deliveries to one publish and find one committed reservation at the crash checkpoint. After recovery the naïve run shows two reservations and stock 8. The protected run shows one reservation and stock 9 and returns the original ID. **A01–A02.**
- **SC-002 — Replay shares one durable effect.** A new request with equivalent payload and a distinct intent can succeed independently. Each case of changed semantics under a reused identity produces zero additional effects. The interrupted transaction leaves zero partial records before recovery, and two competing workers for one operation return one stable result and leave one effect. **A03–A06.**
- **SC-003 — Scheduling preserves capacity and a successful result.** Both replay modes leave one appointment and its original allocations. The protected replay returns its successful appointment ID. Each tested contention dimension has one winner and zero losing allocations. The adjacent slot succeeds, and the changed-slot reuse leaves the original intact. **A07–A09.**
- **SC-004 — Evidence is reproducible and inspectable.** A reviewer starting from a clean checkout reproduces the comparison, then locates the checkpoint, restart, redelivery, and independent outcomes in the retained evidence without running services. The report rejects the purposely incomplete run, and the retained artifacts contain zero credentials or private data. **A10.**
- **SC-005 — Every producer scene is classified and traceable.** The package contains all FR-011 assets and a 3–4 minute script. Every scene is classified and each claim about an observed run traces to its recorded evidence. The first handoff is usable with the verified inventory comparison alone. **ST-04.**

## Assumptions

- The supplied [Alpha requirements](../../docs/product/RFP/source/02-requirements.md) and [Alpha build brief](../../docs/product/RFP/source/04-alpha-build-plan.md) define the required local qualification environment. Their named baseline and development constraints carry into planning. Code layout, commands, dependency pins, and numeric wait budgets are planning details. This draft assumes no throughput or completion-time threshold beyond bounded readiness and checkpoint waits.
- Begin each independent comparison in a fresh namespace. The case that adds a new intent after recovery deliberately continues its protected run. Use one worker for controlled crash comparisons and multiple workers for the explicit contention tests.
- The first producer handoff covers verified inventory. Extend it to scheduling after verification, using the [video production brief](../../docs/product/RFP/source/05-video-production-brief.md). Alpha delivers the producer materials.
- Primary Persona pins and Support/Admin mapping remain pending validation. The actor labels explain the intended users and do not grant permissions.

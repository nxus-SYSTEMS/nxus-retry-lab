# Tasks · Cross-broker scheduling recovery

**Inputs** · [Clarified spec](spec.md), [implementation plan](plan.md), [research](research.md), [data model](data-model.md), [CLI contract](contracts/runner-cli.md), [evidence contract](contracts/comparison-evidence.md), and [validation guide](quickstart.md).

**Tests** · Write each behavior or contract test before its implementation and verify it fails for the intended reason. Qualify with real local broker delivery and independent PostgreSQL readbacks. Retain the real incomplete scheduling capture chosen in Clarify. The separate synthetic missing-proof exercise in Option B is deferred.

**Format** · `[ID] [P?] [Story?] Description`. Paths are repository relative. A `[P]` task may run alongside the listed disjoint tasks after all its prerequisites pass. Give each concurrent live task a separate named project and export directory.

## Phase 1 · Setup

- [X] T001 [P] Verify the locked CPython 3.11 base and comparison-extra environments in `pyproject.toml` and `uv.lock`. Record the local Unix-socket Docker context, pinned ARM64 images from `compose.yaml`, and start/reset prerequisites from `docs/demo-runbook.md` for later clean qualification.
- [X] T002 [P] Record the existing command outcomes and archive hashes using `tests/test_trace_report.py`, `evidence/scheduling/comparison.json`, `evidence/inventory/comparison.json`, and the complete and incomplete bundles under `evidence/broker-comparison/phase-9/`. Verify established v1 and inventory v2 replay with the base install before changing scheduling behavior.

## Phase 2 · Shared foundations

Keep existing behavior checks passing at the foundation handoff. The new CLI selector expectations in T003 are expected to fail until T020. T005 covers Git fixture lookup, and T016–T017 cover source drift across runner and export phases before T019.

### Tests first

- [X] T003 [P] Add CLI contract tests in `tests/test_retry_cli.py` for `--scenario scheduling`, omitted and explicit inventory with the existing canonical inventory invocation, unsupported values, wrong profile or ownership, invalid or in-checkout output, and preservation of the RabbitMQ-only commands. Assert stable stdout and verdict exit meanings. Depends on T001–T002.
- [X] T004 [P] Add scheduling fixture and trial contract tests in `tests/test_broker_trial_contract.py` for the existing envelope, the A07 seed `{}`, one fixed 30-minute aligned half-open UTC slot, scenario and mode binding, distinct trial destinations, and scheduling on JetStream through the comparison route. Retain inventory and legacy transport constraints. Depends on T001–T002.
- [X] T005 [P] Add Git fixture verification tests in `tests/test_trace_report.py` for exact scheduling fixture bytes from the allowlisted Git blob, an absent or mismatched blob despite a clean checkout, and unsupported path selection. Keep the existing inventory fixture checks. Depends on T001–T002.
- [X] T006 [P] Add scheduling v2 structure tests in `tests/test_broker_comparison_evidence.py` for declared scenario binding across index, manifest, trace, invocation and typed snapshots. Include mixed or substituted scenarios, invalid shapes, duplicate slot or run identifiers, unsafe paths, digest failures, and byte-compatible archived v1 and inventory v2 reading. Depends on T001–T002.

### Implementation

- [X] T007 [P] Extend the allowed scheduling comparison combinations in `src/retry_lab/contracts.py` using the existing versioned envelope. Keep operation type `book_appointment` with patient, provider, location, room, equipment and slot start. The scheduling seed is `{}`. Preserve the existing booking and inventory identity rules. Depends on T004.
- [X] T008 [P] Generalize clean-revision fixture verification in `src/retry_lab/trace.py` to the fixed allowlisted `scenarios/inventory.json` and `scenarios/scheduling.json` paths. Verify the digest of the exact loaded bytes against the recorded revision. Preserve existing source sampling, clean-tree qualification and inventory callers. Depends on T005.
- [X] T009 Extend `src/retry_lab/comparison_evidence.py` with exact scenario-discriminated validation and serialization for v2 scheduling. Bind scenario, comparison ID, run ID, broker, mode and destination through references and trace rows. Exactly RabbitMQ and JetStream, each with naïve and protected slots. Run IDs and transport destinations are distinct. An unstarted slot has a reason and carries no run or artifact references. Keep the typed inventory shape and existing containment, digest, byte-bound and atomic-index rules. Depends on T006–T008.

## Phase 3 · US1 · Verify protected booking recovery (P1)

**Goal** · Prove matched commit-before-acknowledgment recovery and the original protected booking on each broker.

**Independent test** · Run one protected trial per broker. Verify one accepted publication, the independent checkpoint read, a confirmed original exit, the attributed redelivery, acknowledgment evidence, one original appointment, four unchanged allocations, and the original appointment ID returned by each replacement.

### Tests first

- [X] T010 [P] [US1] Add scheduling supervisor tests in `tests/test_retry_supervisor.py` for empty initial independent scope, accepted publication, the paused commit checkpoint, confirmed exit before replacement, matching redelivery, acknowledgment attempt separated from confirmation, and phase bounds. Check exact published request versus canonical UTC intent and the preservation of earlier observations at a deadline. Depends on T009.
- [X] T011 [P] [US1] Add protected scheduling effect tests in `tests/test_broker_comparison_evidence.py` for before/after booking IDs and fields, exactly one patient, provider, room and equipment allocation, and matching return, receipt and stored result. Cover a different allocation despite equal counts, missing required proof, and a wrong protected return or durable result preserved alongside another independently established contradiction. Depends on T009.
- [X] T012 [P] [US1] Add a real two-broker protected-pair test in `tests/acceptance/test_scheduling_broker_comparison.py` using `tests/acceptance/conftest.py` for a separately owned comparison project. Assert the empty independent read before publication, exact checkpoint and recovery rows, original-ID replay, and a recorded replacement acknowledgment attempt in each broker's trial for AC-01 and AC-02. Depends on T009.

### Implementation and verification

- [X] T013 [US1] Extend `src/retry_lab/runner.py` to load the A07 fixture for either broker through the existing comparison supervisor. Use `src/retry_lab/store.py` and its independent repeatable-read snapshots. All five lists are empty in the initial snapshot. Preserve the exact validated request used for the wire-body hash. Within a trial the event, operation and wire bytes match across deliveries. Preserve the existing transport-native publisher acceptance, checkpoint, exit, redelivery, acknowledgment and deadline behavior. Depends on T010–T012.
- [X] T014 [US1] Extend the shared causal and scheduling verifier in `src/retry_lab/report.py` against `specs/003-compare-scheduling-recovery/data-model.md`. One independently read appointment at the checkpoint and after recovery. Exactly one each for patient, provider, room and equipment. Every record refers to the original appointment, fixture resource and slot. The recovered allocation set equals the checkpoint set. Protected replay returns `booked` with the original `appointment_id` and disposition `replayed`. Compare canonical booking intent separately from the exact delivery bytes and each trial's generated IDs. Keep required-proof gaps independent of demonstrable business contradictions. Depends on T011, T013.
- [X] T015 [US1] Run the real protected pair in `tests/acceptance/test_scheduling_broker_comparison.py` and the RabbitMQ A07 protection baseline in `tests/acceptance/test_rabbitmq_scheduling.py`. Record the initial read, checkpoint, original exit, broker-native redelivery, replacement acknowledgment attempt, original return ID, and committed rows for AC-01 and AC-02. Depends on T012–T014.

## Phase 4 · US2 · Compare the naïve control and preserve scheduling controls (P2)

**Goal** · Compare the four matched trials and show that ordinary capacity rules prevent another committed booking even when naïve replay returns a conflict.

**Independent test** · Run the four-slot scheduling command. Verify both naïve trials return `resource_conflict` while keeping the original appointment and allocations. Use the archived checked-in A08–A09 assertions to verify genuine contention, adjacent-slot success and changed-intent refusal.

### Tests first

- [X] T016 [P] [US2] Add naïve result and paired comparison tests in `tests/test_broker_comparison_evidence.py`. Cover resource conflict with the original booking retained, unexpected return versus extra effect, receipt or result mismatch, mixed scenario or fixture, differing runtime/source/fault, duplicate native destination, missing observations and unstarted slots. Assert comparison attribution across different generated appointment IDs. Extend the fixture-load and artifact-publication source-drift tests to scheduling, including publication of the index. Require a diagnostic verdict with retained independently attributable observations in live and replay output. Depends on T015.
- [X] T017 [P] [US2] Add the public four-trial acceptance case in `tests/acceptance/test_scheduling_broker_comparison.py`. Verify all four distinct slots, broker-native observations, exact readback rows and returns, and attributable slot and aggregate verdicts for AC-03 and AC-04. Cover exact-name reset, wrong checkout refusal, separately owned resources surviving reset and unchanged export bytes for AC-06. In `tests/test_retry_cli.py`, extend the source drift regression across scheduling trials and test the diagnostic slots for a clean revision with an absent or mismatched fixture blob. Depends on T015.

### Implementation and verification

- [X] T018 [US2] Extend `src/retry_lab/report.py` to grade both scheduling modes and match four slots by fixture, canonical booking, checkpoint and common runtime. Naïve replay reports `resource_conflict` with disposition `applied` and adds no appointment or allocation. The naïve booking has no protected receipt or operation result. Preserve protected receipts/results, the normal replacement acknowledgment, and independently attributable mismatches if other proof is missing. Depends on T014, T016.
- [X] T019 [US2] Extend the comparison orchestration in `src/retry_lab/runner.py` to select scheduling while retaining inventory as default. Verify the fixture and clean revision before trials and recheck source through publication. Keep project ownership through finalization. Use distinct run destinations, bounded readiness rechecks, and named reasons for unstarted slots, including the four unstarted diagnostic slots for an absent or mismatched clean fixture blob. Depends on T008–T009, T013, T016–T018.
- [X] T020 [US2] Connect the selector and scenario-specific progress in `src/retry_lab/__main__.py` to the shared runner. Keep the existing comparison profile, canonical inventory command behavior, exact reset requirements, and status meanings in `tests/test_retry_cli.py`. Depends on T003, T017, T019.
- [X] T021 [US2] Run the full CLI scheduling acceptance in `tests/acceptance/test_scheduling_broker_comparison.py` and the RabbitMQ A07–A09 coverage in `tests/acceptance/test_rabbitmq_scheduling.py`, including shared-resource and cross-location contention, adjacent slots, and changed-slot identity with no new appointment or allocations and the original booking and allocations intact. Verify the existing four-slot inventory pathway through `tests/acceptance/test_broker_comparison.py`. Depends on T017, T020.

## Phase 5 · US3 · Reproduce and verify the retained evidence (P3)

**Goal** · Make the live result independently reviewable after teardown and qualify the required real incomplete JetStream trial.

**Independent test** · Replay the retained complete scheduling comparison after scoped reset and expect exit 0. Replay the separate real JetStream scheduling capture with a deliberately withheld checkpoint and expect exit 2, the specific gap, and an unknown final effect. A separate labeled synthetic contradiction with complete matched evidence returns exit 1.

### Tests first

- [X] T022 [P] [US3] Extend `tests/test_broker_comparison_evidence.py` with scheduling report and replay contracts. Include a labeled synthetic contradiction under complete matching proof, live/offline verdict agreement, preserved independently demonstrated contradictions when other proof is missing, source and slot substitution refusal, and verdict or report tampering. Preserve older v2 inventory rendering and v1 dispatch. Depends on T021.
- [X] T023 [P] [US3] Add the live `test_missing_jetstream_scheduling_checkpoint` acceptance case to `tests/acceptance/test_scheduling_broker_comparison.py`. Exercise the existing test-only omission with a protected scheduling trial in its own project and accept `RETRY_LAB_SCHEDULING_EVIDENCE_DIR` as a fresh external child. Assert one attributable incomplete slot, three intentionally unstarted slots, scoped reset, identical artifact bytes and offline proof of the missing checkpoint, with the final outcome unknown. Depends on T021.
- [X] T024 [P] [US3] Add baseline reader checks in `tests/test_trace_report.py` for directory and index inputs and replay without services or the optional NATS client. Cover replay of archived inventory/scheduling v1 and inventory v2, retained bytes, and explicit diagnostic labeling when source attribution fails. Depends on T021.

### Implementation and verification

- [X] T025 [US3] Finish the scheduling v2 report renderer, verified replay and diagnostic projection in `src/retry_lab/comparison_evidence.py` and `src/retry_lab/report.py`. Expose the attribution, phase, result, appointment and allocation proof and any independently supported contradiction. Recompute outcomes, preserve readable sibling slots, and validate recorded summaries and Markdown while leaving archived v1 and inventory v2 presentation compatible. Depends on T022, T024.
- [X] T026 [US3] Complete the scheduling test-only capture and export in `tests/acceptance/test_scheduling_broker_comparison.py` through the existing seam in `src/retry_lab/runner.py` and the standard v2 writer. The committed-provenance capture uses the normal fixture and source checks. Run only the protected JetStream slot in this exercise, record the three unstarted reasons, and reset in the test-owned scope. Depends on T023, T025.
- [X] T027 [US3] Execute the complete and incomplete scheduling workflow in `tests/acceptance/test_scheduling_broker_comparison.py` and the contradiction and offline suites in `tests/test_broker_comparison_evidence.py` and `tests/test_trace_report.py`. Verify exits 0, 2 and 1 respectively, expected proof or named gap, replay label, exact reset, and unchanged retained evidence. Repeat offline checks from a locked base environment with the optional client absent. Depends on T025–T026.

## Phase 6 · Integration, qualification and handoff

- [X] T028 Run the full live acceptance suite and both service-free dependency profiles from `specs/003-compare-scheduling-recovery/quickstart.md`. Verify the existing CI profiles in `.github/workflows/ci.yml`, the starter unittest suite and both `src/poc_demo/` scenarios. For `start`, `compare-brokers --scenario scheduling`, and scoped `reset`, measure invocation to first useful flushed progress against the 400 ms guideline. Record the host, load, invocation, phase durations, and impacts of missed targets. Depends on T027.
- [X] T029 Reproduce the documented workflow in a clean reviewed checkout, export both real scheduling bundles externally, replay them after scoped reset and retain exact bytes under `evidence/scheduling-broker-comparison/complete/` and `evidence/scheduling-broker-comparison/incomplete/`. Bind the exercised source paths, revision, fixture, environment and image identities, phase measurements, regression results and artifact hashes in `evidence/scheduling-broker-comparison/qualification.json`. Inspect privacy and preserve the original Alpha and inventory evidence. Depends on T028.
- [X] T030 [P] Link the native stories and their supplied or inferred origins in `docs/product/user-stories.md` and map their acceptance, code and executed revisions in `docs/internal/persona-story-test-index.md`. Keep named Persona and Support/Admin review explicitly pending until validated. Depends on T029.
- [X] T031 [P] Document the new execution cases AC-01 through AC-04 in `docs/user/walkthroughs/scheduling-ac-01-shared-checkpoint.md`, `docs/user/walkthroughs/scheduling-ac-02-protected-recovery.md`, `docs/user/walkthroughs/scheduling-ac-03-naive-control.md`, and `docs/user/walkthroughs/scheduling-ac-04-four-slot-report.md`. Link each guide to the native story, actual steps, source, synthetic input, observations, recovery and cleanup. Depends on T029.
- [X] T032 [P] Document the new offline and failure cases in `docs/user/walkthroughs/scheduling-ac-06-offline-review.md` and write separate guides in `docs/user/walkthroughs/scheduling-ac-07-incomplete-trial.md` and `docs/user/walkthroughs/scheduling-ac-07-observed-contradiction.md`. Trace the former to the real checkpoint-loss capture and the latter to the labeled synthetic contradiction. Prepare the AC-05 and AC-08 cross-references to existing RabbitMQ controls and inventory review. Depends on T029.
- [X] T033 [P] Update `docs/internal/as-built/architecture.md` from the implemented runtime and actual qualification after integration. Document the owned resource boundary, post-commit crash, four-slot delivery, booking readbacks, and offline verification. Verify diagrams and navigation and record the reviewed revision and date. Depends on T029.
- [X] T034 [P] Update `docs/internal/as-built/code-walkthrough.md` from implemented symbols, code paths and test results after integration. Trace scenario selection, publication, broker receipts, booking and allocation readbacks, and the complete and incomplete report paths. Verify navigation and record the reviewed revision and date. Depends on T029.
- [X] T035 [P] Update the concise index and verified workflow in `README.md`, `docs/demo-runbook.md`, `docs/user/getting-started.md`, `docs/user/recovery.md`, and `docs/internal/video-notes.md`. Link scoped reset, retained replay and limitations to evidence. Include a sourced demo script of up to five minutes and a small synthetic team modification exercise. Depends on T029.
- [X] T036 [P] Capture actual scheduling terminal controls for setup, inspection and recovery under `assets/ui/walkthroughs/`. Register originals and separate annotated views in `assets/ui/walkthroughs/manifest.json`, group controls in `docs/user/walkthroughs/controls.md`, and update `docs/internal/ui-assets.md`. Record source, action/result, dimensions, hashes, placement, alt text and privacy/readability review. Depends on T031–T032.
- [X] T037 [P] Extend `tests/test_retry_walkthrough_coverage.py` with feature-qualified scheduling case, role, and control-group coverage and preserved Alpha and inventory guide expectations. Confirm the added expectations fail before updating the catalog and fixture. Depends on T031–T032.
- [X] T038 Update `docs/user/walkthroughs/catalog.json` and `tests/fixtures/supplied_scenarios.json` with the new feature-qualified cases, existing AC-05 and AC-08 references, actual visual placements and native story and requirement links. Run `tools/poc-docs/check_walkthroughs.py` and the walkthrough test coverage. Review guides against their live, replay or synthetic evidence and state known limitations. Depends on T030, T035–T037.
- [X] T039 Rebind `docs/internal/flight-deck/project.yaml` to this feature's native spec, task and requirement IDs, capabilities, and six elements. Attach requirement-scoped evidence records under `evidence/scheduling-broker-comparison/` with artifact and exercised-source hashes. Keep runtime and walkthrough evidence tied to their actual source and leave unsupported or human acceptance states open. Depends on T029–T030, T033–T034, T038.
- [X] T040 Run `tools/aeos-dashboard/poc-self-check` and `tools/aeos-dashboard/poc-flight-deck` commands `doctor`, `generate` and `latest`. Inspect all six elements and actual generated navigation, evidence applicability, artifact hashes, and the distinction between technical qualification and human acceptance. Depends on T039.
- [X] T041 Review the evidence, recorded limits, and linked as-built guidance in `docs/product/next-steps.md`, `docs/product/backlog.md`, `docs/product/roadmap.md`, and `docs/product/sprint-planning.md`. Keep optional refinement and broader broker/platform or human-review work explicitly deferred where applicable. Keep implementation progress in this native task list. Depends on T028–T030, T033–T035, T038, T040.

## Dependencies & Execution Order

### Phase dependencies

- Setup establishes the locked environment and the archive compatibility baseline. The shared foundation precedes the three story phases.
- US1 ends with the independently qualified protected pair at T015. US2 builds on the shared supervisor and verifier and ends with the four-trial workflow at T021. US3 builds on the resulting live evidence and ends with offline qualification at T027.
- Complete integrated qualification at T029 before drafting source-bound walkthroughs, as-built docs and visuals. Flight Deck mapping and the final handoff follow the evidence, catalog and as-built checks.

### Parallel execution examples

| Phase | Independent set after the stated prerequisites | Merge point |
| --- | --- | --- |
| Setup | T001 verifies environment and pins while T002 replays archived evidence offline. | T003–T006 |
| Foundations | T003–T006 edit four separate test files. T007 and T008 can proceed separately once their tests fail for the intended reason. | T009 |
| US1 | T010 supervisor tests, T011 evidence tests, T012 protected live acceptance design. Use a separate named project for live validation. | T013 |
| US2 | T016 evidence tests and T017 live acceptance and CLI tests edit disjoint files. | T018–T021 |
| US3 | T022 comparison evidence, T023 live checkpoint loss, and T024 baseline offline scenarios write separate files. | T025–T027 |
| Handoff | T030–T035 each update distinct documentation paths. T036 and T037 can be developed separately after the guides exist. | T038–T040 |

## Acceptance and evidence trace

| Case | Story and principal requirements | Verification checkpoints |
| --- | --- | --- |
| AC-01 | US1 · FR-001, FR-002, FR-004 | T010, T012, T015, T029 |
| AC-02 | US1 · FR-001, FR-003, FR-004 | T011, T012, T015, T029 |
| AC-03 | US2 · FR-001–FR-004 | T016, T017, T021, T029 |
| AC-04 | US2 · FR-001, FR-003–FR-006 | T016, T017, T021, T025, T029 |
| AC-05 | US2 · FR-008 | T021, T028, T038 |
| AC-06 | US3 · FR-005–FR-007 | T017, T024, T027, T029 |
| AC-07 | US3 · FR-002, FR-003, FR-005–FR-007 | T022, T023, T025–T027, T029 |
| AC-08 | US3 · FR-006, FR-008 | T002, T021, T024, T027–T029, T038 |

SC-001 and SC-002 use the real four-slot evidence and independent booking readback at T021 and T029. SC-003 uses the labeled contradiction and real checkpoint-omission replay at T027 and T029. SC-004 uses the clean checkout and scoped reset at T029. SC-005 uses the existing scheduling and inventory regressions at T021 and T028 and the archived replay checks at T002 and T024.

## Implementation strategy

Use the protected pair as the first engineering milestone. It gives a direct proof of the same committed booking on RabbitMQ and JetStream. Add the naïve controls and public four-slot command next. Complete the real incomplete capture, replay and regressions before qualification and the handoff.

The protected pair is an independently verifiable MVP checkpoint. The full scheduling increment includes all three stories and the qualification work. Option B remains a separate future exercise. If CLI refinement is later selected, use the existing pre/post milestone guidance and verify the affected behavior. [Milestone guidance](../../docs/internal/milestones.md)

## Phase 7: Convergence

- [X] T042 Preserve independently attributable scheduling proof in `src/retry_lab/report.py` when required observations are missing within a trial. Report the named gap, keep the affected outcome unknown and the slot and aggregate incomplete, and retain any attributable replacement, recovery readback, and demonstrated booking or allocation contradiction. Add live-verifier and offline replay regressions in `tests/test_broker_comparison_evidence.py`, including a missing replacement acknowledgment attempt or result alongside a changed recovery allocation and a complete-proof control that still fails. Per FR-005, SC-003, AC-07, T014, T018, T022, and T025 (partial).
- [ ] T043 Preserve independently valid sibling slots during scheduling v2 replay in `src/retry_lab/comparison_evidence.py` and `src/retry_lab/report.py` when an exact four-slot index has a malformed slot-local summary or conflicting run ID or native destination. Keep the aggregate incomplete, mark affected or ambiguous slots unavailable, and preserve normal refusal when the comparison-wide identity or matrix is unusable. Add replay regressions in `tests/test_broker_comparison_evidence.py` for a malformed single slot and a conflict involving two slots, and verify archived v1 and inventory v2 replay still passes. Per FR-005, FR-006, AC-07, and T025 (partial).

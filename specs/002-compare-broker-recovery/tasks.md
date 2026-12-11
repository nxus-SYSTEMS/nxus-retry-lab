# Tasks · Retry Lab Broker Comparison

**Input** · [Clarified specification](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [CLI contract](contracts/runner-cli.md), [evidence contract](contracts/comparison-evidence.md), and [quickstart](quickstart.md).

**Tests** · Add behavior and contract tests before the behavior they exercise. Use synthetic inputs, real local brokers for delivery claims, and separate PostgreSQL connections for the committed outcomes.

**Format** · `[ID] [P?] [Story?] Description`. Paths in task descriptions are relative to the repository root. `[P]` identifies tasks with independent work after their stated prerequisites are complete. Keep one writer per file and use distinct project names and output paths for live tests.

## Phase 1 · Setup

- [X] T001 [P] Capture the CPython 3.11 baseline in a separate reviewed checkout using `pyproject.toml`, `uv.lock`, `tests/test_trace_report.py`, and the bundles in `evidence/inventory/`, `evidence/scheduling/`, and `evidence/qualification/incomplete/`. Record legacy CLI results, v1 replay verdicts, and retained artifact hashes for later comparison.
- [X] T002 [P] Add the opt-in `broker-comparison` extra with `nats-py==2.17.0` in `pyproject.toml` and update `uv.lock` under CPython 3.11. Check locked installs with and without the extra and keep existing RabbitMQ and PostgreSQL client selections.
- [X] T003 [P] Qualify the official `2.15.3-alpine` image candidate on the local macOS ARM64 Docker engine. Resolve and record its ARM64 digest for the future edit to `compose.yaml` and retain existing RabbitMQ and PostgreSQL image pins.

## Phase 2 · Foundations

Complete these prerequisites before starting the story phases.

### Tests first

- [X] T004 [P] Add failing environment tests in `tests/test_retry_environment.py` for default two-service start, comparison opt-in, authenticated NATS readiness, a legacy profile record, exact ownership and confirmation, foreign resources, and time-bounded startup/reset behavior. Include loopback, private-state, concurrent same-project reset/comparison, and ownership refusal before trial writes.
- [X] T005 [P] Add failing v2 contract tests in `tests/test_broker_comparison_evidence.py` for exact and unique broker/mode keys, repeated run IDs or destinations, typed attribution, missing or invalid hashes, unsafe paths, symlink components, special or oversized file types, interrupted exports, and unstarted slots. Use synthetic fixtures and keep the v1 baseline intact.
- [X] T006 [P] Add failing transport-neutral invariant tests in `tests/test_broker_trial_contract.py` for an unchanged v1 envelope, a fresh run and destination per slot, mode-bound store identity, missing or mismatched independent initial stock and reservations, and common inventory request semantics across runs whose encoded bodies contain different run IDs. Add a legacy v1 output regression before extracting shared checks. Depends on T001.

### Shared infrastructure

- [X] T007 [P] Add the optional file-backed JetStream service and data volume on the existing named project network in `compose.yaml`, using the qualified image digest. Use generated credentials, a loopback client endpoint and no published monitoring port. Retain the default service set. Depends on T003 and T004.
- [X] T008 [P] Add shared broker/mode and destination metadata in `src/retry_lab/contracts.py` and preserve the existing per-run transaction and mode binding in `src/retry_lab/store.py` and `src/retry_lab/scenarios/inventory.py`. Keep Envelope v1 and the existing fixture, optionally reusing helpers to compare canonical inputs. Depends on T006.
- [X] T009 Add profile-aware state, verified resource inventory, authenticated JetStream account-info and 60-second readiness in `src/retry_lab/environment.py`. Keep config/credentials private, preserve verified legacy two-service records and reject foreign/ambiguous ownership. Extend the existing per-project operation lock to cover a comparison through finalization and safety cleanup. Refuse conflicting same-project operations while the lock is held. Reset only the exact confirmed project within 15 seconds, including safe recovery from partial reset and preservation of exports. Keep baseline commands free of the optional import. Depends on T002, T004 and T007.
- [X] T010 Add the v2 index/manifest/JSONL model and contained, SHA-256-checked regular artifact primitives in `src/retry_lab/trace.py` and `src/retry_lab/report.py`. Apply the exact four-slot schema, typed per-event attribution, source/dependency/image identity, relative references and unstarted reasons from the evidence contract. Finalize the index after referenced artifacts are written. Share v1 integrity helpers where valid and preserve original v1 projection. Depends on T005 and T008.

## Phase 3 · US1 · Verify protected recovery across both brokers (P1)

**Goal** · Witness the same post-commit, pre-acknowledgment crash and verify protected recovery on both brokers.

**Independent test** · Use the acceptance harness to run one fresh protected trial per broker. Each must show a fresh independent seed read, one accepted publish, a checkpoint read of stock 9 and one reservation, a confirmed exit, matching redelivery, an acknowledgment attempt, and final stock 9 with the same reservation and returned ID (AC-01, AC-02).

### Tests first

- [X] T011 [P] [US1] Add adapter tests in `tests/test_retry_jetstream.py` for a single expected-stream positive PubAck with duplicate false or absent, the same durable consumer and stream sequence across delivery counts 1 and 2, and acknowledgment invocation with confirmed or unknown receipt. Cover rejected or uncertain publish, changed consumer, wrong sequence/count, and a scheduled acknowledgment whose client call never begins. Depends on T009.
- [X] T012 [P] [US1] Specify a real two-broker protected test in `tests/acceptance/test_broker_comparison.py` with a separate comparison-project fixture in `tests/acceptance/conftest.py`. Check independent SQL snapshots before publication, while the original worker is parked and after recovery, including the original reservation ID returned by each replacement. Depends on T008 and T009.
- [X] T013 [P] [US1] Add failing causal and deadline tests in `tests/test_retry_supervisor.py` for commit-before-ack, held checkpoint readback, distinct replacement after confirmed exit, retry-window handling, and replacement acknowledgment attempts. Check a missed observation, an extra or premature delivery, one deadline across each multi-event phase, and separate cleanup budgets. Verify cleanup does not erase prior observations. Depends on T008 and T010.

### Implementation and verification

- [X] T014 [P] [US1] Add `src/retry_lab/transports/jetstream.py` with a run-scoped subject, file-backed stream and named durable pull consumer created before publishing, explicit acks, one message per fetch, one pending ack, initial AckWait of 30 seconds and a delivery limit of three. Bind both workers to that existing consumer. Emit native acceptance and delivery facts. Record the replacement acknowledgment attempt at the bounded `ack_sync()` call and preserve unknown receipt on optional confirmation timeout. Depends on T011.
- [X] T015 [P] [US1] Preserve mandatory routed confirmation, original/redelivery flags and channel-local evidence in `src/retry_lab/transports/rabbitmq.py` while exposing the broker facts needed by the shared worker. Preserve v1 output, existing RabbitMQ behavior and unknown server receipt unless separately observed. Verify with `tests/test_retry_rabbitmq.py`. Depends on T001, T008 and T013.
- [X] T016 [US1] Select the owned adapter in `src/retry_lab/runner.py` and reuse one worker, store, and supervisory fault path. Trace the actual outer commit, read PostgreSQL independently before publication, while the first worker is parked and after recovery, confirm exit, and only then allow replacement on the original destination. Apply the CLI phase budget table with the shared 15-second commit/checkpoint and replacement handling/ack phases, 45-second replacement-redelivery window, 150-second trial ceiling, and separate 5-second safety cleanup. Omit ack, negative ack, progress extension or consumer reset for the first delivery. Preserve legacy execution and output. Depends on T009, T010, T012, T013, T014 and T015.
- [X] T017 [US1] Run the real protected pair via `tests/acceptance/test_broker_comparison.py` and the existing inventory regression in `tests/acceptance/test_rabbitmq_inventory.py`. Qualify the timing boundary with the chosen NATS client/image and retain the per-broker publish, delivery and independent database observations for AC-01 and AC-02. Depends on T016.

## Phase 4 · US2 · Show the duplicate effect in the control (P2)

**Goal** · Show how the matched naïve control changes the committed result and make the four trials comparable in one live report.

**Independent test** · Run both naïve trials from fresh state, then run the four-slot command. For each naïve case confirm stock changes from 9 to 8 and the final rows contain the original reservation and a second distinct one-unit reservation for the same intent (AC-03, AC-04).

### Tests first

- [X] T018 [P] [US2] Add failing CLI contract cases in `tests/test_retry_cli.py` for the opt-in start, four-slot command, wrong profile and unsafe/pre-existing/in-checkout output refusal, scoped reset, a fully owned but unready project with four unstarted slots, useful flushed progress, structured stdout and verdict exit codes. Depends on T017.
- [X] T019 [P] [US2] Add matcher and report cases in `tests/test_broker_comparison_evidence.py` for a second publisher attempt even when suppressed, additional deliveries, native metadata substitution, body/identity changes within a trial, and fixture, fault, application or common PostgreSQL/dependency mismatches across trials. Include missing, wrongly attributed and valid contradictory independent stock or row snapshots at checkpoint and recovery for both modes. Depends on T010 and T017.
- [X] T020 [P] [US2] Extend `tests/acceptance/test_broker_comparison.py` with two real naïve controls and full CLI coverage. Assert distinct run namespaces, retention of the original row, one accepted publication per trial, ordered observations, and comparable results without equating broker fact fields or trial request IDs. Depends on T017.

### Implementation and verification

- [X] T021 [US2] Implement the matched comparison and per-trial causal verifier in `src/retry_lab/report.py`. Compare canonical input, source and common dependencies across slots, and broker service identity within each broker pair. Separate eligibility and completeness of causal proof from the evaluation of observed stock, reservation rows, and protected return ID. In the live view separate publish, delivery, committed effects, ack attempt and optional confirmation. Preserve observed contradictions alongside missing proof. Depends on T019.
- [X] T022 [US2] Add the sequential `rabbitmq|jetstream × naive|protected` orchestration in `src/retry_lab/runner.py`. Validate the fixture before mutation, use fresh independent slots, hold the owned project lock and attempt remaining slots only while the same scope is usable. Keep prior evidence and record explicit unstarted reasons, including service readiness timeout after successful owner/profile verification. Preserve recovery diagnostics and all safely attributable observations. Reuse T021 for final verdicts. Depends on T020 and T021.
- [X] T023 [US2] Wire `start --profile broker-comparison` and `compare-brokers --project NAME --output DIRECTORY` through `src/retry_lab/__main__.py` with fresh outside-checkout exports, safe progress/recovery feedback and exit codes 0 verified, 1 invalid/rejected or fully observed contradiction, and 2 incomplete. Keep legacy `run`, `compare`, default `start`, and `reset` usage. Depends on T009, T018 and T022.
- [X] T024 [US2] Run `tests/acceptance/test_broker_comparison.py` for the matched four-slot live result. Check both naïve results, the protected result and the report proof references. Measure invocation to first useful flushed progress on the qualified local host. Record the command, host, observed time and any missed 400 ms target and user impact separately from readiness and retry times. Depends on T023.

## Phase 5 · US3 · Reproduce or review the comparison (P2)

**Goal** · Reproduce the comparison locally and independently review complete, contradicted and incomplete evidence after teardown.

**Independent test** · From a clean checkout, run and reset the owned project, then verify the retained complete bundle offline. Replay a separate real JetStream trial without the required checkpoint observation and check that its outcome remains unknown. Exercise the fully observed contradiction and mixed incomplete/contradiction cases in deterministic verifier tests (AC-05–AC-08).

### Tests first

- [X] T025 [P] [US3] Extend `tests/test_broker_comparison_evidence.py` and `tests/test_trace_report.py` with path and directory replay, tampered files/hashes, cross-run substitutions, missing index, conflicting saved summary, one invalid slot with unaffected valid siblings, missing and extra proof, full contradiction, mixed incomplete/contradiction, dirty/unknown source diagnostics, and acknowledgment with unknown confirmation. Assert the replay label and verdict parity, unknown affected outcomes, 0/1/2 results, and legacy v1 reads without the extra. Depends on T024.
- [X] T026 [P] [US3] Add real incomplete-checkpoint and clean-checkout reset coverage in `tests/acceptance/test_broker_comparison.py`. Give every live operation its own named project or serial ownership. Include an unrelated disposable project, retained export bytes and an ownership-denied reset scenario. Implement `test_missing_jetstream_checkpoint` as a test-only real protected JetStream/PostgreSQL run. Withhold its checkpoint observation, use the normal v2 writer with three explicitly unstarted slots, and accept the fresh outside-checkout `RETRY_LAB_COMPARISON_EVIDENCE_DIR` from the quickstart. Check cleanup and preserved bytes after fixture teardown. Depends on T024.
- [X] T027 [P] [US3] Add CPython 3.11 locked service-free comparison-extra coverage in `.github/workflows/ci.yml` alongside the baseline install without the extra. Keep baseline test collection and v1/v2 offline replay service-free without NATS installed. Keep real Docker acceptance a separate local qualification and fail that run when the selected comparison prerequisites are missing. Depends on T002 and T024.

### Implementation and verification

- [X] T028 [US3] Add v1/v2 dispatch and report replay in `src/retry_lab/report.py` and `src/retry_lab/__main__.py`. Keep offline replay free of broker services and the optional client. Validate contained artifact hashes and the exact slot matrix before using values for attribution. Treat a bad index as unavailable evidence and isolate invalid slots when the index is valid. Reuse the live verifier, recompute outcomes, flag discrepancies in saved summaries, label recorded replay and preserve independently supported contradictions. For legacy commands under the comparison profile, retain only the original v1 service and dependency fields in `src/retry_lab/trace.py` and their callers. Depends on T025.
- [X] T029 [US3] Exercise scoped reset and offline replay in `tests/acceptance/test_broker_comparison.py` and regress legacy v1 with `tests/acceptance/test_rabbitmq_evidence.py`. Verify live/offline exit 0 after shutdown, real incomplete trial exit 2 with a named missing checkpoint and unknown outcome, and recorded replay after both services and the optional client are absent. Compare the unrelated project's resource IDs and external export hashes before and after reset. Verify legacy RabbitMQ behavior when both profiles exist. Depends on T026 and T028.

## Phase 6 · Integration, evidence and handoff

- [X] T030 Run the starter checks and both `src/poc_demo/` scenarios from `specs/002-compare-broker-recovery/quickstart.md`, run the service-free tests in `tests/` with and without the extra, and run all real tests in `tests/acceptance/` on qualified local macOS ARM64. Include legacy RabbitMQ inventory, scheduling and replay, all four new inventory slots, contradiction and incomplete verdicts, reset safety and privacy checks. Record commands, results and limitations under `evidence/broker-comparison/qualification.json`. Depends on T027 and T029.
- [X] T031 Use the quickstart on a clean reviewed implementation revision. Export both bundles outside the checkout and verify them after teardown before retaining their exact bytes under `evidence/broker-comparison/complete/` and `evidence/broker-comparison/incomplete/`. Check the source revision and tree state before and after execution. Record the producing revision, hashes of exercised source and test files, platform, dependencies, image digests, phase timings and artifact hashes in `evidence/broker-comparison/qualification.json`. Keep historic Alpha bytes and review all new exports for credentials, private paths and personal data. Depends on T030.
- [X] T032 [P] Update `docs/product/user-stories.md` and `docs/internal/persona-story-test-index.md` with the three native stories, their supplied or inferred origins, AC links, tested code and execution revision. Keep named Persona validation, including Support/Admin and its recovery needs, visibly pending until backed by an appropriate decision. Depends on T031.
- [X] T033 [P] Add individual setup, launch, result, recovery and cleanup walkthroughs for AC-01 through AC-04 in `docs/user/walkthroughs/ac-01-shared-checkpoint.md`, `docs/user/walkthroughs/ac-02-protected-recovery.md`, `docs/user/walkthroughs/ac-03-naive-control.md`, and `docs/user/walkthroughs/ac-04-four-slot-report.md`. Use numbered synthetic inputs, source and run references, and interactive visual anchors. Depends on T031.
- [X] T034 [P] Add offline, incomplete, contradiction and reset walkthroughs in `docs/user/walkthroughs/ac-05-offline-review.md`, `docs/user/walkthroughs/ac-06-incomplete-trial.md`, `docs/user/walkthroughs/ac-07-contradiction.md`, and `docs/user/walkthroughs/ac-08-scoped-reset.md`. Use the deterministic verifier test for AC-07 and label its evidence as synthetic. Include exact steps, source, roles, samples, limits, recovery and cleanup. Depends on T031.
- [X] T035 [P] Update `docs/internal/as-built/architecture.md` from reviewed code and verified runs. Explain the owned service boundary, shared supervisor, durable-consumer/queue redelivery, PostgreSQL proof, and live/offline flow. Check diagram rendering and record the update date and reviewed source revision. Depends on T031.
- [X] T036 [P] Update `docs/internal/as-built/code-walkthrough.md` with implemented source paths and symbols, relevant acceptance and service-free tests, and causal links from publish through offline verdict. Verify source navigation and record the update date and reviewed source revision. Depends on T031.
- [X] T037 [P] Update `README.md`, `docs/demo-runbook.md`, `docs/user/getting-started.md`, `docs/user/recovery.md` and `docs/internal/video-notes.md` with verified setup, the inventory comparison, recovery/cleanup, replay commands, limits, a setup-to-cleanup demo script suitable for a video of up to five minutes, and a small synthetic modification exercise. Label retained playback and identify the longer live timer when using that playback in the demo. Preserve links to legacy demos, retain a concise document index, and date the video notes. Depends on T031.
- [X] T038 Capture actual terminal actions and outcomes for the eight walkthroughs in `assets/ui/walkthroughs/broker-comparison/` and register them in `assets/ui/walkthroughs/manifest.json`. Group setup, inspection and recovery controls in `docs/user/walkthroughs/controls.md` and index them in `docs/internal/ui-assets.md`. Preserve clean originals and separate annotation layers, with source and action/result provenance, dimensions, hashes, target placements, alt text, usage rights and a manual privacy/readability review. Depends on T033 and T034.
- [X] T039 First extend `tests/test_retry_walkthrough_coverage.py` with the expanded case, role and control expectations alongside exact Alpha A01–A10 regression checks. Then project AC-01–AC-08 into `tests/fixtures/supplied_scenarios.json` and `docs/user/walkthroughs/catalog.json` using native story, requirement and feature-qualified links. Connect the new guides to their interactive screenshots and actual evidence. Check live, offline and synthetic exercises according to their own source and mode. Run `tools/poc-docs/check_walkthroughs.py` against the catalog and inspect links, visuals and known gaps. Depends on T032, T033, T034 and T038.
- [X] T040 Attach reviewed evidence to the new exact FR/task/capability mappings in `docs/internal/flight-deck/project.yaml`, using requirement-scoped qualification records under `evidence/broker-comparison/`. Use Flight Deck qualification records with requirement-specific artifact and scope hashes for the inputs actually exercised at each recorded revision. Keep runtime and later walkthrough checks tied to their respective source and avoid hashing the qualification record or mapping that contains its reference. Leave unsupported evidence open. Verify the six elements with `tools/aeos-dashboard/poc-self-check` and `tools/aeos-dashboard/poc-flight-deck` commands `doctor`, `generate` and `latest`. Inspect generated navigation, source revisions, scope hashes, limitations and the treatment of pending acceptance. Keep the Alpha FR results out of the new scope. Depends on T030, T031, T035, T036 and T039.
- [X] T041 Review the delivered commands, source-bound evidence, documentation links/diagrams and remaining limits in `docs/product/next-steps.md`, `docs/product/backlog.md`, `docs/product/roadmap.md` and `docs/product/sprint-planning.md`. Keep this task list authoritative for completion. Record cross-broker scheduling as the next increment and other host or human acceptance gaps where applicable. Consider post-MVP CLI/documentation refinement only as an optional follow-on. Depends on T032, T035, T036, T037, T039 and T040.

## Dependencies and execution order

- **Setup and foundations.** T001–T003 are independent. T004, T005 and T006 cover distinct test files. T007 and T008 can proceed in parallel after their prerequisites. Complete T009 and T010 before US1.
- **US1.** T011–T013 can run in parallel after foundations. T014 and T015 use different adapters. Integrate them through the shared supervisor at T016 and verify the protected pair at T017.
- **US2.** T018–T020 can run in parallel after T017. Complete the matcher, orchestration and CLI in order (T021 → T022 → T023). Use T024 to check the full comparison.
- **US3.** T025–T027 can run in parallel after T024. T028 adds replay, and T029 verifies retained outcomes after reset.
- **Handoff.** Capture reviewed evidence after integration. T032–T037 can proceed on disjoint documents after T031. Finish the interactive visuals, catalog and Flight Deck review before T041.

## Acceptance and evidence trace

| Case | Story and requirements | Verification tasks |
| --- | --- | --- |
| AC-01 · Shared crash boundary | US1 · FR-001, FR-002 | T012, T013, T016, T017 |
| AC-02 · Protected result | US1 · FR-001, FR-003, FR-004 | T011, T012, T014, T017 |
| AC-03 · Naïve duplicate effect | US2 · FR-001, FR-002, FR-003, FR-005 | T019, T020, T021, T024 |
| AC-04 · Four-slot report | US2 · FR-001, FR-006, FR-007 | T018, T019, T020, T024 |
| AC-05 · Offline review after teardown | US3 · FR-006, FR-007, FR-008 | T025, T028, T029, T031 |
| AC-06 · Incomplete evidence | US3 · FR-002, FR-003, FR-007, FR-008, FR-009 | T005, T013, T025, T026, T029, T031 |
| AC-07 · Observed contradiction | US3 · FR-004, FR-005, FR-007 | T019, T021, T025, T030 |
| AC-08 · Reproduction and cleanup | US3 · FR-008, FR-009 | T002, T004, T009, T026, T029, T031 |

SC-001 is exercised by T017 and T024. SC-002 is exercised by T017. SC-003 is exercised by T024. SC-004 is exercised by T025, T029 and T031. SC-005 is exercised by T024, T029 and T031. The walkthroughs use these native cases, with reviewed results linked in T039 and T040.

| Flight Deck element | Planned source evidence |
| --- | --- |
| Functional | FR-001–FR-007 · AC-01–AC-04, AC-07 · T017, T024, T030 |
| UX | FR-001, FR-006, FR-008, FR-009 · AC-04–AC-06, AC-08 · T023, T024, T029, T038–T039 |
| Safety | FR-003, FR-007, FR-009 · AC-06–AC-08 · T009, T025, T029, T031 |
| Verification | FR-002–FR-008 · AC-01–AC-07 · T017, T024, T029–T031 |
| Training | FR-006, FR-008 · AC-04–AC-08 · T033–T039 |
| Readiness | FR-001, FR-008, FR-009 · AC-05, AC-06, AC-08 · T027, T029–T031, T040 |

## Implementation strategy

Start with US1 as the smallest useful comparison. T017 is the checkpoint for deciding whether the two brokers prove the same protected business result. Then complete US2 for the naïve controls and US3 for reproduction and offline review. The planned inventory increment is complete after the four-trial comparison, legacy regression, retained evidence and handoff. Cross-broker scheduling follows in a future increment.

## Phase 7: Convergence

- [X] T042 Separate proof completeness from business-result classification in `src/retry_lab/report.py`. Preserve and report a valid final PostgreSQL readback and any independently supported contradiction when later cleanup evidence is missing. Keep a slot incomplete when its protected return ID is missing even if its stock also contradicts expectations. Cover both cases in `tests/test_broker_comparison_evidence.py` per FR-004, FR-007, AC-06, AC-07, and SC-004 (contradicts)
- [X] T043 Carry a runner-observed phase deadline into the v2 slot verdict, named phase, and recovery guidance in live export and offline replay. Keep the slot incomplete when sufficient events were collected before the runner recorded an actual deadline failure, and distinguish that case from an inconsistent saved summary. Add a late-verification timeout regression in `tests/test_broker_comparison_evidence.py` per FR-007, FR-009, and T025 (partial)
- [X] T044 Recheck checkout identity after each v2 trial and before finalizing the comparison in `src/retry_lab/runner.py`. Mark affected provenance diagnostic when the source changes, preserve already attributable observations, and prevent committed-source qualification for an affected export. Add an orchestration regression for a change during the final slot in `tests/test_retry_cli.py` per FR-008, T031, and the plan's verification scope (contradicts)
- [X] T045 Flush useful startup and reset progress before blocking environment work in `src/retry_lab/__main__.py`. Keep exact reset confirmation and ownership checks, include safe project and phase context, test message ordering, and remeasure on the qualified host against the 400 ms guideline per T023, T024, and Constitution III (partial)
- [X] T046 Update `specs/002-compare-broker-recovery/quickstart.md` for the implemented CLI and link directly to the three-image comparison setup in `docs/demo-runbook.md`. Verify the setup path from a clean checkout where NATS still needs provisioning per FR-008, AC-08, and T031 (partial)

## Phase 8: Convergence

- [X] T047 Report each independently established protected-result contradiction in live export and offline replay in `src/retry_lab/report.py`. Check the returned reservation ID against the independently observed original even when stock also differs. Preserve both contradictions together, and keep the slot incomplete when required proof is missing. Add a combined regression in `tests/test_broker_comparison_evidence.py` per T042, FR-004, FR-007, AC-06, AC-07, and SC-004 (partial)
- [X] T048 Extend v2 source checks in `src/retry_lab/runner.py` and `src/retry_lab/comparison_evidence.py` to cover fixture loading and artifact export through index publication. Associate the fixture with the recorded source identity. Mark affected evidence diagnostic while preserving attributable observations. Add regressions for a change during fixture loading and during artifact writing, and assert live and replay provenance agree per T044, FR-008, T031, and the plan's verification scope (partial)
- [X] T049 Exercise the broker comparison quickstart from a clean reviewed checkout with the pinned NATS image absent from an isolated local ARM64 Docker engine. Confirm absence, follow the documented pull, then verify the four trials, exact-name reset and offline replay on the same engine. Record the engine and image checks and retain unrelated images and resources per T046, FR-008, AC-08, and T031 (partial)
- [X] T050 Qualify the updated broker-comparison runtime on a clean reviewed revision after T047–T049. Bind fresh live and replay evidence to that revision and its exercised source and artifact hashes. Update the applicable Flight Deck runtime mappings and reviewed as-built links while retaining the original qualification and captures at their original revision. Verify evidence applicability and the six generated views per FR-008, T031, T035, T036, T040, and the plan's verification scope (partial)

## Phase 9: Convergence

- [X] T051 Evaluate independently attributable protected application outcomes and durable results even when stock or reservation rows already contradict expectations in `src/retry_lab/report.py`. Report a recorded stock refusal or mismatched durable result alongside the stock contradiction in live export and offline replay. Preserve the incomplete verdict when required proof is missing. Add combined regressions in `tests/test_broker_comparison_evidence.py` per T047, FR-004, FR-007, AC-06, AC-07, and SC-004 (partial)
- [X] T052 Bind the exact loaded inventory fixture bytes to the recorded revision before assigning committed provenance in `src/retry_lab/runner.py` and the v2 evidence path. Keep an export diagnostic when the bytes cannot be verified against that revision, even if the before-and-after checkout samples match. Verify that live export and replay agree and preserve attributable observations. Add a regression that supplies different fixture bytes between clean source checks per T048, FR-008, AC-08, and T031 (partial)

---
description: "Dependency-ordered tasks for nxus-retry-lab Alpha"
---

# Tasks: nxus-retry-lab Alpha

**Input** · [Clarified specification](spec.md), [implementation plan](plan.md), [research](research.md), [data model](data-model.md), [CLI contract](contracts/runner-cli.md), [evidence contract](contracts/message-evidence.md), and [validation guide](quickstart.md).

**Organization** · US1–US4 correspond to native stories ST-01–ST-04. Acceptance work is tests-first. Write the relevant tests and record a meaningful failure before adding the behavior. Existing scaffold tests are compatibility evidence only.

**Format** · `- [ ] T001 [P] [US1] Action with path`. `[P]` allows parallel work with disjoint ownership and satisfied prerequisites. IDs in the dependency suffix are prerequisites. Paths in task lines are relative to the repository root.

## Phase 1 — Setup

**Purpose** · Establish the toolchain and disposable local services independently.

- [X] T001 [P] Set CPython 3.11 for development and CI in `.python-version`, preserve `requires-python = ">=3.11"` and starter entry points in `pyproject.toml`, configure a CPython 3.11 job in `.github/workflows/ci.yml` using `uv sync --locked --python 3.11` and the starter unittest checks, and resolve `aio-pika`, Psycopg 3, and pytest in `uv.lock` under 3.11.
- [X] T002 [P] Define the local `lab` profile in `compose.yaml` with pinned RabbitMQ and PostgreSQL image digests, health checks, loopback host endpoints, and Compose-project-scoped networks and volumes.

## Phase 2 — Foundational

**Purpose** · Establish the common message/run contracts and safe service ownership. Pass the phase's tests before starting product behavior.

- [X] T003 [P] Write failing tests for the v1 envelope, admitted run/scenario/operation pairings, immutable event and operation IDs, and separation of `Outcome` from delivery metadata in `tests/test_retry_contracts.py`. **Depends on** T001, T002.
- [X] T004 [P] Write failing start and reset ownership tests in `tests/test_retry_environment.py` for colliding names, arbitrary endpoints, mismatched `--confirm`, bounded readiness/teardown, and evidence preservation. Test refusal of similarly named unrelated resources before any side effect. **Depends on** T001, T002.
- [X] T005 [P] Implement the versioned envelope, transport operations, `RunSpec`, `Outcome`, and `RunReport` in `src/retry_lab/contracts.py`. Apply “Validate version, admitted IDs, operation type, and scenario-specific fields before effectful work.” **Depends on** T003.
- [X] T006 [P] Implement task-owned Compose startup, loopback AMQP and PostgreSQL probes, private per-project configuration, deadline handling, and exact-ownership teardown in `src/retry_lab/environment.py`. Keep CLI arguments and evidence clear of credentials. **Depends on** T002, T004.

## Phase 3 — US1 / ST-01 · Witness the committed change and redelivery (P1, first proof)

**Goal** · Produce a real inventory comparison from one persistent routed publish per mode, after stopping a worker at the postcommit/pre-ack checkpoint.

**Independent test** · From fresh paired runs, read stock 9 while each worker is parked. Confirm process exit, restart on the same queue/store, and broker redelivery of the original event, operation and body. Check stock 8 with two distinct reservations in naïve mode and stock 9 with one reservation and the original ID in protected mode. A01–A02.

- [X] T007 [P] [US1] Write failing start/run/compare/reset CLI contract tests in `tests/test_retry_cli.py` for argument validation, fresh output paths, immediate progress, bounded phases, and distinct failure/incomplete exit codes. **Depends on** T005, T006.
- [X] T008 [P] [US1] Write failing live A01/A02 scenarios in `tests/acceptance/test_rabbitmq_inventory.py` using isolated real services and helpers in `tests/acceptance/conftest.py`. Assert one persistent routed publish attempt and positive confirmation per mode, real parked-worker exit, matching broker redelivery and body digest, independent stock 9 and one reservation at each checkpoint, final stock 8/two reservations versus 9/one reservation plus one receipt and one operation result with the original ID. Assert the comparison index, hashed run manifests/traces and concise report. Test nonpositive and noninteger inventory quantities with zero effects before adding behavior and test the direct apply_delivery interface. **Depends on** T005, T006.
- [X] T009 [P] [US1] Write failing adapter tests in `tests/test_retry_rabbitmq.py` for mandatory routing, publish returns and negative/unknown confirms, explicit ack/reject, and no automatic re-publish or requeue loop. **Depends on** T005, T006.
- [X] T010 [P] [US1] Model the inventory fixture and mutation contract in `scenarios/inventory.json` and `src/retry_lab/scenarios/inventory.py`. Enforce “Inventory quantity is a positive integer.” Use ten units and one one-unit request across both modes. **Depends on** T008.
- [X] T011 [P] [US1] Implement durable single-node RabbitMQ classic queues, persistent mandatory publish and confirms, explicit settlement, prefetch one, and broker delivery metadata in `src/retry_lab/transports/rabbitmq.py`. Capture returns even when the broker also confirms the publish. **Depends on** T008, T009.
- [X] T012 [US1] Implement initial inventory storage and an independent read-only readback in `src/retry_lab/store.py`. Persist stock keyed by `(run_id, item_id)` with “a nonnegative committed quantity” and distinct reservation IDs. Commit the protected receipt, stable result and guarded effect together under “Unique `(run_id, logical_consumer_id, event_id)`” and “Unique `(run_id, operation_type, operation_id)`”. Implement `apply_delivery(envelope, mode)` with an explicit outer write transaction and no open implicit transaction. Expose the postcommit barrier after that outer commit. **Depends on** T008, T010.
- [X] T013 [P] [US1] Implement append-only, supervisor-ordered JSON Lines capture and phase-labelled durable observations from the message/evidence contract in `src/retry_lab/trace.py`. Capture the source, fixture and service identities and distinguish client ack attempts from broker evidence. Write run manifests, the comparison index, trace hashes and concise report. Export partial comparisons with available leg references and explicit missing phases. **Depends on** T008.
- [X] T014 [US1] Implement the first `run_scenario` and matched comparison path in `src/retry_lab/runner.py`. Use different run IDs and isolated queue/store state per mode. Hold at the named postcommit/pre-ack checkpoint, read through a separate connection, force-stop only the parked worker, confirm exit and recover the same delivery with no second publish. Use the T013 writer even when one leg cannot finish. **Depends on** T010, T011, T012, T013.
- [X] T015 [US1] Wire `start`, `run`, `compare`, and `reset` through `src/retry_lab/__main__.py` and the `retry-lab` script in `pyproject.toml`. Apply the documented monotonic deadline budget, exact confirmation, exit codes, and ownership checks to the normal CLI path. Flush the first useful progress state before waiting for services. **Depends on** T007, T014.
- [X] T016 [US1] Run A01/A02 with the real local services on CPython 3.11 and verify the joined comparison by independent readback in `evidence/inventory/comparison.json`. Run only A01/A02 at this checkpoint. Use a fresh output outside the checkout root against a reviewed local source revision, then promote the bundle to the retained path with original revision and execution-time scope hashes. Keep captures without clean source identity diagnostic. **Depends on** T015.

- [X] T017 [US1] Start the first producer handoff from T016’s verified inventory comparison. Create the outline in `media/shot-list.md`, observed timeline in `media/observed-timeline.md`, and initial source/run/observation links in `media/scene-evidence.json`. Complete the full FR-011 package in T033. **Depends on** T016.

## Phase 4 — US2 / ST-02 · Distinguish replay, changed input, and new intent (P1)

**Goal** · Extend the protected inventory path with intentional new operations, a durable terminal conflict, precommit rollback and concurrent claims.

**Independent test** · Run A03–A06 on the inventory fixture without scheduling. A new intent with the same payload creates a second reservation. Either form of reused-ID conflict leaves its original effect intact and allows the next valid delivery. The precommit stop leaves stock 10 and no writes until redelivery recovers one effect. Two simultaneous workers for one intent return the same result with one effect.

- [X] T018 [P] [US2] Add failing A03–A06 coverage in `tests/acceptance/test_rabbitmq_inventory.py`. For A03 require stock 8 and two distinct reservations. For A04 isolate operation reuse with a fresh event and event reuse with a fresh operation ID, require matching conflict attribution, and test a valid follow-up in each run. For A05 witness receipt, result and reservation writes inside the open transaction, verify stock 10 and zero writes after exit and before restart, then require original broker redelivery and one receipt, result and effect. For A06 use independent sessions, distinct events and a shared pre-transaction gate. Verify stock 9, one reservation and result, both receipts pointing to that result, and identical returned results. **Depends on** T016.
- [X] T019 [P] [US2] Write failing semantic-identity and result tests in `tests/test_retry_identity.py`. Check “An event ID is not part of operation equivalence.” Check that display metadata, delivery flags, counts, and harness timestamps do not alter typed equivalence. **Depends on** T016.
- [X] T020 [US2] Complete typed claim arbitration in `src/retry_lab/contracts.py` and `src/retry_lab/store.py` using a new statement after losing a unique insert at Read Committed. Enforce “Completed outcome data is immutable.” Preserve the original binding, record a separate terminal diagnostic with no raw payload or secret, and handle fresh-event equivalent intent and interrupted transactions. **Depends on** T018, T019.
- [X] T021 [US2] Extend `src/retry_lab/runner.py`, `src/retry_lab/trace.py`, and `src/retry_lab/transports/rabbitmq.py` for the precommit checkpoint, explicit terminal reject without requeue after a durable conflict record, same-run continuation, and independent session synchronization for the race. Trace the staged-write checkpoint and independent readback after confirmed exit and before replacement for A05. **Depends on** T020.
- [X] T022 [US2] Run A03–A06 under CPython 3.11 in `tests/acceptance/test_rabbitmq_inventory.py` and retain observed identity outcomes, post-exit rollback readback, and the single durable result of the race in `evidence/inventory/identity-verification.json`. **Depends on** T021.

## Phase 5 — US3 / ST-03 · Separate booking replay from resource contention (P2)

**Goal** · Use the verified shared harness for invented fixed-slot bookings.

**Independent test** · Run A07–A09 on a separate scheduling fixture. The naïve retry reports `resource_conflict` and protected returns the original appointment ID. Both preserve the original allocation set. For genuinely distinct intents, test patient/provider/room/equipment separately, including cross-location provider and adjacent boundary cases. Verify zero losing allocations and preservation of the original after changed-slot reuse.

- [X] T023 [P] [US3] Create deterministic A07–A09 fixtures in `scenarios/scheduling.json` with invented IDs, fixed slots, independent capacity cases, one shared provider across locations, and a valid adjacent interval. **Depends on** T022.
- [X] T024 [P] [US3] Write failing A07–A09 live tests in `tests/acceptance/test_rabbitmq_scheduling.py`. Assert real redelivery for both modes, one booking and its original allocations, naïve `resource_conflict` and protected original appointment ID, one success and one `resource_conflict` per independently contested resource in both modes, zero losing allocations, and the original allocation set. Keep the previously allocated resource constant for the adjacent-slot case. Require isolated cross-location provider contention. In protected A09, use a fresh event with the reused operation ID and an otherwise available changed slot, and verify only the original allocation set remains. Include failing tests for equivalent UTC offset normalization and rejection of unaligned and offset-less inputs with zero effects. **Depends on** T022.
- [X] T025 [P] [US3] Implement typed booking validation in `src/retry_lab/scenarios/scheduling.py` and `src/retry_lab/contracts.py`. Apply “Scheduling uses one 30-minute half-open interval on the fixed UTC grid with a separate global resource ID for each kind.” Normalize valid offset-bearing times and reject unaligned or offset-less inputs. **Depends on** T023, T024.
- [X] T026 [P] [US3] Implement atomic booking and independent allocation readback against the documented booking input contract in `src/retry_lab/store.py`. Use “a unique `(run_id, resource_kind, resource_id, slot_start_utc)`” for patient, provider, room, and equipment. Apply “Location describes the booking and does not scope a capacity key.” Roll back every attempted allocation on a known occupancy conflict before preserving any stable refusal. Use a savepoint for partial allocations without treating its release as an outer commit. **Depends on** T023, T024.
- [X] T027 [US3] Integrate booking with the shared runner, CLI and evidence in `src/retry_lab/runner.py`, `src/retry_lab/__main__.py`, and `src/retry_lab/trace.py`. Preserve naïve capacity checks and protected replay, and read the appointment and resource set through independent before/after sessions. **Depends on** T025, T026.
- [X] T028 [US3] Run A07–A09 against real local RabbitMQ and PostgreSQL on CPython 3.11 and retain the verified booking comparison and conflict/redelivery observations in `evidence/scheduling/comparison.json` and `evidence/scheduling/capacity-verification.json`. Run from a reviewed source revision into a fresh location outside the checkout, then promote verified evidence with execution-time scope hashes. **Depends on** T027.

## Phase 6 — US4 / ST-04 · Reproduce the proof and use recorded evidence (P3)

**Goal** · Provide a clean-checkout rerun, service-free evidence review and a provenance-linked producer package.

**Independent test** · Reproduce the comparison from a clean local checkout and inspect it after teardown using only saved artifacts. Also inspect an actual incomplete run and verify it fails offline validation. Trace each observed claim in the producer package to its recorded evidence. A10 and FR-011.

- [X] T029 [P] [US4] Write failing A10 verifier tests in `tests/test_trace_report.py` and `tests/fixtures/incomplete-run.jsonl`. Add the actual incomplete-run test in `tests/acceptance/test_rabbitmq_evidence.py` using the documented test-only control point. Withhold the checkpoint observation, bound cleanup, and export the partial comparison to `RETRY_LAB_EVIDENCE_DIR`. Require offline exit `2`. Reject a missing checkpoint/redelivery, mismatched or truncated evidence, incomplete independent readback, partial allocation artifacts, substituted expected results, tampered hashes, and forged or conflated ack provenance. Verify the report can run without service connections. **Depends on** T028.
- [X] T030 [P] [US4] Draft the clean-checkout start, run, reset, offline review and incomplete-run recovery in `docs/demo-runbook.md`, using the command contracts and a dedicated disposable project. Include one small synthetic fixture modification exercise and the evidence review steps. **Depends on** T028.
- [X] T031 [US4] Implement the standalone report that reads the existing comparison index and validates digests in `src/retry_lab/trace.py` and `src/retry_lab/__main__.py`. Recompute outcomes from independent rows, require both matched legs for verified results and classify readable partial indexes as incomplete, separate live observations from recorded replay, and return the documented 0/1/2 statuses. **Depends on** T029.
- [X] T032 [US4] Execute A10 from a reviewed clean local checkout using `docs/demo-runbook.md` on CPython 3.11. Record actual complete and separate incomplete harness runs, scope-limited reset and offline replay after teardown, and verify no private content in `evidence/qualification/clean-checkout.json`. Require an observed reproduction to claim A10. Use a reviewed clean committed candidate under current Git authorization and unique paths outside the checkout. Keep the actual incomplete comparison distinct from synthetic verifier fixtures. **Depends on** T030, T031.

- [X] T033 [US4] Complete the 3–4 minute producer package started from the first inventory trace. Finish the inventory material and add verified scheduling in `media/script.md`, `media/captions.vtt`, `media/shot-list.md`, `media/architecture.svg`, `media/architecture.md`, `media/observed-timeline.md`, `media/scene-evidence.json`, `media/stills/inventory-before.png`, `media/stills/inventory-after.png`, `media/stills/scheduling-before.png`, and `media/stills/scheduling-after.png`. Include exact start, run, reset and capture instructions. Verify revision/run/observation links, live/replay/illustration labels, and capture privacy. **Depends on** T017, T028, T032.

## Phase 7 — Polish and cross-cutting verification

**Purpose** · Complete the project-specific training, as-built documentation, Flight Deck and verified handoff. Documentation drafts can follow stable individual flows. Final acceptance depends on integrated evidence.

- [X] T034 [P] Revalidate the native requirement, task, capability and six-element bindings in `docs/internal/flight-deck/project.yaml` against `specs/001-retry-recovery-lab/spec.md` and `specs/001-retry-recovery-lab/tasks.md`. Preserve the reader-compatible headings and verify every referenced task resolves.
- [X] T035 [P] Write the six source-traced inventory walkthroughs in `docs/user/walkthroughs/a01-inventory-negative-control.md`, `docs/user/walkthroughs/a02-protected-replay.md`, `docs/user/walkthroughs/a03-fresh-intent.md`, `docs/user/walkthroughs/a04-identity-conflict.md`, `docs/user/walkthroughs/a05-rollback.md`, and `docs/user/walkthroughs/a06-operation-race.md`. Use verified inventory source and outcomes. **Depends on** T022.
- [X] T036 [P] Write source-traced scheduling guides from the reviewed run and constraints in `docs/user/walkthroughs/a07-scheduling-replay.md`, `docs/user/walkthroughs/a08-resource-contention.md`, and `docs/user/walkthroughs/a09-changed-slot.md`. **Depends on** T028.
- [X] T037 [P] Write the A10 clean-checkout and offline evidence guide in `docs/user/walkthroughs/a10-clean-checkout-evidence.md`. Show the completed and incomplete paths, including actual scoped reset and retained evidence. **Depends on** T032.
- [X] T038 Build all ten catalog rows and control groups in `docs/user/walkthroughs/catalog.json` and `tests/fixtures/supplied_scenarios.json`. Capture real terminal controls and review views under `assets/ui/walkthroughs/manifest.json`, preserve clean captures and separate annotations, link declared visuals into each A01–A10 walkthrough, record Step 0 setup, Step 1 launch, numbered fixtures, actual actions, effects, recovery, scoped cleanup, gaps, source IDs, alt text and bounded crops, and index rights/provenance in `docs/internal/ui-assets.md`. Add project-specific actor, control, and scenario coverage in `tests/test_retry_walkthrough_coverage.py`. **Depends on** T035, T036, T037.
- [X] T039 [P] Write the actual architecture and verify its diagrams in `docs/internal/as-built/architecture.md`, using the integrated code and exercised failure boundaries. Include the review date and reviewed source revision. **Depends on** T028, T031.
- [X] T040 [P] Write the file/symbol and test walkthrough in `docs/internal/as-built/code-walkthrough.md` using actual code, file/symbol paths and test results. Include the review date and reviewed source revision. **Depends on** T028, T031, T032.
- [X] T041 [P] Update source-bound Persona/test results in `docs/product/user-stories.md` and `docs/internal/persona-story-test-index.md`. Explicitly retain any pending primary or Support/Admin Persona mapping. Replace scaffold-oriented instructions with links to validated lab flows in `docs/user/getting-started.md`, `docs/user/recovery.md`, `docs/internal/demo.md`, and `README.md`. Update `docs/product/backlog.md`, `docs/product/roadmap.md`, and `docs/product/sprint-planning.md` with useful index links and any explicit deferrals. **Depends on** T032, T038, T039, T040.
- [X] T042 Verify the integrated product and documented workflows on CPython 3.11. Run all pure pytest suites, the actual live cases, the baseline unittest suite and both starter demos. Capture execution-time scope hashes and rerun integrated proofs from a reviewed local source revision before binding final-scope evidence. Update `.github/workflows/ci.yml` with locked pure pytest coverage and record local live-service qualification separately. Check `docs/user/walkthroughs/catalog.json` using the portable checker and `tests/test_retry_walkthrough_coverage.py`. Inspect workflows, control annotations, privacy and navigation, and verify as-built file, symbol, test and diagram links after T038. Record actual feedback timing against the Constitution’s 400 ms guideline where feasible, deadline phases and scoped results or gaps in `evidence/qualification/final-review.json`. **Depends on** T033, T034, T038, T039, T040, T041.
- [X] T043 Bind applicable qualification after T042 in `evidence/qualification/flight-deck.json` and `docs/internal/flight-deck/project.yaml`. Use actual execution revision and UTC time, artifact digests, execution-time scope hashes, and separate records for separate scopes. Run the bundled self-check, doctor, generation and latest from `tools/aeos-dashboard/` on an authorized clean committed candidate for displayed scope claims. Inspect all six outputs and record the dashboard review in `evidence/qualification/flight-deck-review.json`. Keep working-tree, stale or unsupported evidence diagnostic. **Depends on** T042.
- [X] T044 Finalize the local handoff in `docs/internal/video-notes.md` and `docs/product/next-steps.md` from T043 evidence. Stamp the reviewed revision and date, link verified flows and any recorded milestones, and record deferred validation honestly. **Depends on** T043.

## Dependencies & execution order

```text
Setup T001–T002 → Foundation T003–T006
  → US1 T007–T017 (A01–A02 and producer kickoff) → US2 T018–T022 (A03–A06)
  → US3 T023–T028 (A07–A09) → US4 T029–T033 (A10 and producer package)
  → Integrated verification T042 → Flight Deck T043 → Local handoff T044

Verified inventory T016 → First producer package T017
Verified scheduling T028 + T032 + T017 → Finish producer package T033

T034 native mapping + T035–T038 walkthroughs + T039–T040 as-built
  + T041 navigation/personas → T042 evidence and reviews → T043 Flight Deck
```

### Safe parallel execution

| Lane | Example | Integration rule |
| --- | --- | --- |
| Setup and foundation | T001 and T002 have disjoint files. After setup, draft pure contract and ownership tests T003/T004 concurrently, then implement T005/T006 after their respective failures. | Integrate both foundation contracts before story behavior. |
| US1 | T007–T009 are disjoint test files. After the required failures, T010, T011 and T013 can be written by separate owners before T014. | One owner per Compose project, shared adapter, store, runner or CLI file. Use separate service namespaces for independent runs. |
| US2 | T018 live cases and T019 pure identity tests can be drafted together. | Keep the shared inventory test file under one owner. T020 and T021 integrate sequentially before the live proof. |
| US3 | T023 scheduling fixture and T024 scheduling tests can draft against the fixed contract in parallel. T025/T026 own separate files after the failing test baseline. | Run the tests with T023 integrated before writing behavior. Join the implementations in T027 and verify the shared harness. |
| US4 | T029 offline tests and T030 runbook can draft independently. T017 starts the producer handoff in US1 as soon as T016 has source-bound inventory evidence. | T031 follows a failing verifier test. T032 needs the working report and runbook. Scheduling scenes wait until T028 and T032 have qualified evidence. |
| Cross-cutting | T035–T037 own separate guides. T039 and T040 may draft separately when their code is stable. | T038 owns final catalog and visual links. Finalize the as-built docs after integration, before the handoff. Re-run shared verification before a dependent task claims completion. |

### Native Flight Deck mapping

Bind all six existing elements to the active feature artifacts: `specs/001-retry-recovery-lab/spec.md` and `specs/001-retry-recovery-lab/tasks.md`. The initial native mapping is present. Revalidate it in T034 and attach source-scoped evidence in T043 after T042 checks. Actual qualification and any human acceptance are separate from task completion.

| Element | Requirements | Native tasks and applicable evidence |
| --- | --- | --- |
| `functional` | FR-001–FR-007 | T010–T016, T020–T022, T025–T028. Use the real A01–A09 readbacks. |
| `ux` | FR-001, FR-003, FR-008–FR-010 | T007, T015, T021–T022, T030–T032, T035–T038. Exercise CLI, continuation, report and scoped recovery. |
| `safety` | FR-003, FR-009, FR-010 | T004, T006, T018, T021–T022, T029–T032, T038, T043. Inspect ownership, terminal and incomplete cases and privacy. |
| `verification` | FR-004–FR-010 | T008–T016, T018–T022, T024–T032, T042–T043. Bind observations to original source, fixtures and artifact hashes. |
| `training` | FR-008, FR-010, FR-011 | T030, T032–T033, T035–T041, T043–T044. Review actual guides, controls, as-built navigation and the producer package. |
| `readiness` | FR-008–FR-011 | T001–T002, T032, T033, T039–T044. Use reproduced checkout, resolved pins, and explicit gaps. |

For each requirement, publish the relevant native task IDs, scoped evidence references, and supported capability relationships in the local config. Coverage or qualification objects may cite the tested requirements, actual result, artifact digest and current applicability. Use a separate schema-v1 qualification record for each distinct result/scope as needed, with real `executed_at`, `source_revision`, `scope` and contained artifact references. A stale, dirty, unsupported, or mismatched artifact remains diagnostic. No copy of the checkboxes belongs in the dashboard.

### Near-final validation

- For T038, the walkthrough catalog includes ten distinct source-traced A01–A10 entries, using native US/FR IDs with the supported A-case projection. Use the ST story links in prose. Keep each link inside the repository and use reviewed regular public paths. Group actual terminal captures by run controls, record inspection and reset/recovery. Preserve clean screenshot originals, separate annotation layers, provenance, dimensions, hashes, captions and readability/privacy checks. Label schematics and recorded replay.
- In T042 use a verified CPython 3.11 interpreter for `PYTHONPATH=src python3 -m unittest discover -s tests -v` and `PYTHONPATH=src python3 -m poc_demo --scenario success` / `--scenario failure`, as well as the live pytest suites. Use `python3 tools/poc-docs/check_walkthroughs.py --root . --catalog docs/user/walkthroughs/catalog.json` and inspect real workflows, images and navigation in T042. In T043 use `ruby --disable-gems tools/aeos-dashboard/poc-self-check` and `poc-flight-deck doctor`, `generate` and `latest` via the same bundled Ruby invocation. Inspect all six outputs before claiming dashboard scope coverage. [Flight Deck guide](../../docs/internal/flight-deck/README.md) · [Walkthrough contract](../../tools/poc-docs/CONTRACT.md)
- If checkpoint tags are authorized, use the documented immutable annotated tags at meaningful verified milestones, such as T016 and T043. Keep the optional adversarial review as a follow-on if selected. The planned product is headless, so browser UI refinement is deferred. [Milestones](../../docs/internal/milestones.md)

## Implementation strategy

1. **First proof** · Complete T001–T016 and verify US1 independently. A broker-marked redelivery and independent committed effect are both needed. Use this trace to start the producer handoff in T017 before scheduling work.
2. **Required Alpha** · Extend inventory correctness in US2, reuse the harness for US3, and complete the rerun, evidence and producer obligations in US4. Keep the first proof and other material tests intact.
3. **Local handoff** · Integrate the six Flight Deck elements, ten tested walkthroughs, actual as-built diagrams and source-linked results. For missing Persona pins, including Support/Admin, keep the documented pending state until independently validated. Finish with the tested limitations and remaining work. Before source-bound proof runs T016, T028 and T032, use a currently authorized reviewed local commit of the relevant source. Check the staged credential guard before any authorized commit. Capture the exact execution SHA and scope hashes before writing retained evidence. A working or unavailable revision supports diagnostic review only. Milestone tags follow verification and do not substitute for execution identity. The task list is the native implementation progress record. [Credential guard](../../docs/internal/security.md)

# Implementation Plan: nxus-retry-lab Alpha

**Feature** · `specs/001-retry-recovery-lab` | **Local Git branch** · `main` | **Date** · 2026-12-10 | **Spec** · [Clarified Stage 2 draft](spec.md)

## Summary

Build a headless Python runner that demonstrates a real RabbitMQ redelivery after a PostgreSQL commit and a worker crash before acknowledgment. Start with naïve and protected inventory runs, then use the same runner, envelope, and evidence contracts for synthetic scheduling. The protected worker commits event receipt, a stable operation result, and any business change in one outer transaction. The pre-ack checkpoint follows the successful outer commit, including when a nested savepoint is used for a business refusal. The supervisor controls the failure and an independent read-only connection verifies what committed. The recorded comparison remains reviewable offline.

The clarified rule in FR-003 applies to a conflicting delivery only. Record the terminal conflict, settle that delivery without another attempt, preserve the original result and business state, and continue with the next valid request in the same run. An unexpected mismatch in what the experiment observes still invalidates the proof.

## Technical Context

| Area | Planned baseline |
| --- | --- |
| Language and toolchain | CPython 3.11 for development, CI, and acceptance. Retain `requires-python = ">=3.11"`, set `.python-version` to `3.11`, and resolve and commit the `uv` lock under 3.11 during implementation. |
| Dependencies | `aio-pika` over AMQP, Psycopg 3, RabbitMQ, PostgreSQL, and a Docker Compose v2 `lab` profile. Pin tested Python dependencies and service-image digests when building the slice. |
| Storage | One PostgreSQL service containing isolated run namespaces, a durable run-scoped RabbitMQ queue, and versioned JSON Lines observations. Keep transient run exports under an fresh output root outside the checkout and retain one separately reviewed comparison per proven scenario without changing its execution identity. |
| Testing | Run the repository's existing `unittest` and synthetic success/failure demos for scaffold compatibility. Use `pytest` for the new pure contract and report tests and real-broker/database acceptance A01–A10. Test before implementing each behavior. |
| Platform | Local macOS ARM with Compose for the first development proof. Plan Python 3.11 CI and record every actual host and service-image architecture in evidence before making platform claims. |
| Project type and scale | One Python package with a thin CLI, isolated worker processes, two deterministic scenarios, and two modes. One worker for crash comparisons, two for explicit races. |
| Time budgets | Start with 60 s for local service readiness after images are available, 10 s for publisher confirmation, 15 s each for readiness at the consumer, named checkpoint, and broker redelivery, 5 s each for observed worker exit and for an individual independent SQL connection or query, and 120 s per single run as a hard ceiling. Allow 15 s separately for scoped teardown. Use monotonic deadlines, cap child waits by the remaining run budget, and record observed timings. These are local test defaults, not a throughput or availability target. |
| Boundaries | Local task-owned services and disposable identities only. Synthetic inputs, project-scoped reset, no browser UI or model, and no nxusKit or private factory checkout at runtime. |

Start each source-bound milestone from a reviewed local commit when authorized. Keep early captures at their original revision and rerun integrated verification before binding final-scope qualification.

The numeric budgets, canonical slot width, transaction pattern, and CLI names below are planning decisions. Revisit them against observed traces without weakening acceptance. [Research and alternatives](research.md)

## Constitution Check

Reviewed before research and again against the Phase 1 contracts. The gates pass at design level. Acceptance evidence will come from later implementation.

| Principle | Design requirement carried forward |
| --- | --- |
| I · Empathy and useful outcomes | Preserve ST-01–ST-04 and A01–A10. Keep primary and Support/Admin Persona mappings pending until identified and validated. Trace, diagnostic, and scoped reset flows cover the known operator needs without adding an admin console. |
| II · Predictable and accessible interaction | Use plain-text diagnostics, explicit run states, bounded waits, and a displayed cleanup target with explicit confirmation. Retain unknown outcomes for inspection and avoid repeating a possibly successful publish. |
| III · Responsive behavior with honest measurement | Print and flush the first useful progress state before waiting on external work. Measure time to first feedback against the Constitution’s 400 ms guideline where feasible and record the observed time and deadline outcomes on the qualification host. Keep service startup and experiment duration separate. |
| IV · Small core and explicit boundaries | Shared runner, transport, store and evidence contracts with thin scenario and CLI adapters. Use real local dependencies for the qualifying slice. |
| V · Meaningful verification | Tests first for effect counts, conflict completion, rollback, concurrency, and missing evidence. Real isolated worker and service runs prove A01–A09. A10 includes a clean checkout, reviewer replay, and insufficient-evidence rejection. |
| VI · Safe and truthful exploration | Scoped service ownership, invented identifiers, redacted typed evidence, and separate live, replayed, and illustrative sources. No credential in traces, screenshots, or command evidence. |
| VII · Repeatable demonstration and complementary docs | Clean-checkout run guide, two comparison flows, producer handoff with a 3–4 minute script, and near-final project-specific walkthroughs and as-built docs. Include one small team modification exercise using synthetic fixtures. |
| VIII · Deliberate debt and lightweight governance | Native Tasks will own implementation progress. Source revision and observations own evidence. Coordinate disjoint research and document work where safe and verify integration before dependent work. |

## Project Structure

### Documentation (this feature)

- [Research](research.md) records Phase 0 decisions and reviewed sources.
- [Data model](data-model.md) defines durable identity, result, and allocation boundaries.
- [Runner and CLI](contracts/runner-cli.md) defines the local operator interface and ownership rules.
- [Message and evidence](contracts/message-evidence.md) defines the transport-neutral payloads, observations, and offline verifier.
- [Quickstart](quickstart.md) documents the planned clean-checkout verification and diagnostics.

### Source Code (repository root)

Expected production paths for the next stages:

```text
pyproject.toml, .python-version, uv.lock, compose.yaml
.github/workflows/ci.yml
src/retry_lab/
├── __main__.py
├── contracts.py
├── environment.py
├── runner.py
├── store.py
├── trace.py
├── transports/rabbitmq.py
└── scenarios/{inventory,scheduling}.py
scenarios/{inventory,scheduling}.json
tests/acceptance/{test_rabbitmq_inventory,test_rabbitmq_scheduling,test_rabbitmq_evidence}.py
tests/{test_retry_contracts,test_retry_environment,test_retry_cli,test_retry_rabbitmq,test_retry_identity,test_trace_report}.py
docs/demo-runbook.md
evidence/
media/
```

Keep common semantics in the runner and store. The RabbitMQ adapter owns broker actions and metadata. The supervisor owns isolated worker lifecycle, deadlines, and independent observations. The PostgreSQL adapter owns the transaction and separate verifier connection. Scenario adapters own business rules and effect-specific readback. Preserve scaffold-test entry points until an explicitly planned migration has equivalent coverage.

## Design and validation order

1. **Inventory and crash evidence** · A01–A06, FR-001–FR-006. Establish the confirmed-publish and witnessed-failure path with A01/A02. Verify 8 units and two reservations in the naïve comparison versus 9 and one stable result in the protected comparison. Add fresh intent, terminal conflict with a valid follow-up, rollback, and genuine two-worker contention. Generate the minimal comparison index, hashed run manifests, and concise report as part of this first slice. A live test and independent readback can qualify the inventory trace and seed the producer package before the standalone offline verifier exists.
2. **Synthetic scheduling** · A07–A09, FR-001–FR-005 and FR-007. Reuse the harness. Reserve patient, provider, room, and equipment in a single atomic booking. Keep global resource identities stable across locations. Exercise competing bookings and adjacent slots as well as the naïve false rejection and protected replay.
3. **Reproduction and evidence handoff** · A10, FR-008–FR-011. Run the documented flows from a clean checkout into fresh paths outside the checkout. Exercise a separate actual incomplete comparison using the test harness. Verify trace diagnostics independently and reject that comparison offline, and build the video-production package from the measured evidence. Add scheduling scenes after verification.

The two-worker tests use independent sessions and a shared start gate before the contested transaction. Crash runs use one isolated channel-bearing worker, with the supervisor holding the barrier before acknowledgment. The independent verifier records state while the first worker is parked and after recovery. For A05 the supervisor first witnesses completed writes within the open transaction. The independent verifier then reads the rolled-back state after confirmed exit and before restarting.

## Flight Deck, walkthroughs, and handoff

`docs/internal/flight-deck/project.yaml` binds the active spec and task file, the six elements below, and native requirement, task, and capability IDs. The requirement headings use the pinned reader’s syntax. The native task file owns progress. Attach evidence references only after the corresponding proof and workflow checks in T042, with original source and scope provenance.

| Element | Native mapping target | Later evidence |
| --- | --- | --- |
| `functional` · Functional coverage | FR-001–FR-007 | Actual A01–A09 run results and independent readbacks |
| `ux` · User experience | FR-001, FR-003, FR-008–FR-010 | Operator flow, readable progress and recovery diagnostics, offline report, and scoped reset walkthrough |
| `safety` · Safety and authority | FR-003, FR-009, FR-010 | Terminal-conflict continuation test, cleanup ownership checks, trace and screenshot privacy review |
| `verification` · Verification | FR-004–FR-010 | Source-bound qualification JSON linked to retained comparisons and failed/incomplete evidence |
| `training` · Documentation and training | FR-008, FR-010, FR-011 | Walkthrough catalog, annotated control visuals, producer-package manifest and reviewer navigation |
| `readiness` · Repository readiness | FR-008–FR-011 | Reproduced clean checkout, lock and image identity, qualified flows, and explicit gaps |

Schedule one catalog-resolved guide for each A01–A10, with shared setup or fixture instructions linked where appropriate. Include native story and FR references and the portable checker’s supported scenario-ID projection for A01–A10. Preserve the native ST IDs in prose and keep the ignored intake out of portable catalog paths. Use Step 0 setup, Step 1 launch, numbered synthetic samples, exact observed actions/results, recovery and scoped cleanup, and gap/evidence links. Capture and group actual terminal controls and report views by operator purpose and state. Preserve clean originals and separate annotation layers, with source revision, dimensions, hashes, alt text, and privacy/readability review. Label schematics and recorded replay clearly. This headless lab needs no browser UI refinement.

Near completion, run the product and walkthrough checks in T042, including structural and project-specific catalog checks and manual review of actual workflows, images, privacy, navigation, and limitations. In T043 attach applicable evidence, run the bundled self-check and Flight Deck doctor, and generate and inspect all six outputs from an authorized clean committed candidate. Preserve earlier producer evidence at its original revision. Record requirement-scoped qualification JSON with original execution revision, UTC time, validated artifact hashes, and run-evidence links. Capture execution-time scope hashes if evidence is committed later. Do not infer human acceptance from a passing check. An artifact or structural check alone does not establish user acceptance. Finalize the [as-built architecture](../../docs/internal/as-built/architecture.md) and [code walkthrough](../../docs/internal/as-built/code-walkthrough.md) after integration and before handoff, with source revision and review date. Allow independent, disjoint draft sections once their code is stable. Check final as-built links against actual walkthrough files after catalog integration. Verify links and diagrams and update the [persona trace index](../../docs/internal/persona-story-test-index.md), [video notes](../../docs/internal/video-notes.md), and short product handoff then. [Flight Deck instructions](../../docs/internal/flight-deck/README.md) · [Walkthrough contract](../../tools/poc-docs/CONTRACT.md)

## Complexity Tracking

No constitutional exception is needed. The local broker, transactional store, and real process failure are necessary proof components. A single transport, shared runner, and two small scenario adapters bound the scope.

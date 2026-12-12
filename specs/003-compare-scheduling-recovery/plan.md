# Implementation Plan · Cross-broker scheduling recovery

- **Branch** · `retry-lab-scheduling-comparison`
- **Date** · 2026-12-11
- **Spec** · [Clarified cross-broker scheduling specification](spec.md)
- **Base** · `b6c177c`

## Summary

Extend the existing broker comparison to replay the same A07 booking on RabbitMQ and JetStream in naïve and protected modes. Reuse the current booking transaction, comparison supervisor, and independent PostgreSQL readback. Add scheduling to the typed v2 evidence reader and writer. Qualify the full four-trial comparison and a separate live JetStream scheduling trial with the checkpoint deliberately withheld. Replay both bundles after scoped reset.

## Technical Context

| Area | Decision |
| --- | --- |
| Language and tools | CPython 3.11 and the existing `uv` lock workflow. The package retains Python 3.11+ support. |
| Dependencies | Keep the locked Psycopg and aio-pika clients, the opt-in `broker-comparison` extra with `nats-py==2.17.0`, and the Compose pins for RabbitMQ, PostgreSQL and NATS. |
| Storage | Reuse the current PostgreSQL booking schema, A07 fixture, capacity rules and protected receipts and results. Read the initial, checkpoint and recovered state on independent connections. |
| Interface | Extend `compare-brokers` with `--scenario scheduling`. Omission and explicit inventory both select the existing inventory workflow. Keep v1 replay and the original inventory v2 bundle shape and rendering. |
| Target platform | Qualify locally on macOS ARM64 with the pinned Linux ARM64 images. CI runs service-free checks for the base install and comparison extra. |
| Responsiveness and bounds | Flush useful progress before blocking service work. Measure time to the first useful flushed progress against the 400 ms guideline for `start`, `compare-brokers --scenario scheduling`, and scoped `reset`. Record phase durations separately. Use the existing comparison phase limits, including a 150-second trial ceiling. |
| Scale and testing | Four sequential isolated trials and one separate live incomplete exercise. Run tests first for selection, causal proof, scheduling effects, provenance, and replay compatibility. Regress RabbitMQ A07–A09 and both inventory workflows. |
| Constraints | Use only invented data, the existing local broker profile, fresh exports outside the checkout, and exact-name scoped reset. Retain source-bound complete and incomplete evidence. The synthetic missing-proof exercise from Option B is deferred. |

[Research decisions](research.md) · [CLI contract and phase limits](contracts/runner-cli.md)

## Constitution Check

| Principle | Gate |
| --- | --- |
| I · Empathy and useful outcomes | Trace scheduling engineer, application engineer, and reviewer journeys to AC-01–AC-08. Keep named Persona and Support/Admin recovery review explicitly pending where appropriate. |
| II · Predictable and accessible interaction | Keep explicit scenario selection, named progress and failure phases, unknown outcomes for proof gaps, and exact project confirmation for reset. |
| III · Responsive behavior with honest measurement | Record the qualified host, load, exact invocation, and measured first progress for each command. Record readiness, recovery, and teardown durations separately. Report missed targets with their effect on the user. |
| IV · Small core and explicit boundaries | Reuse the worker, transaction, transports, owned profile, evidence writer and offline reader. The baseline and replay remain usable without NATS client installation. |
| V · Meaningful verification | Plan tests before implementation. Require real broker-observed delivery, independent PostgreSQL reads, retained incomplete replay, and clean-checkout regression evidence. |
| VI · Safe and truthful exploration | Scope the trial and reset to the named local project. Keep fixtures synthetic and compare broker observations separately from durable business effects. |
| VII · Repeatable demonstration and documentation | Plan the quickstart, workflow and recovery guides, actual visuals, and as-built materials after integration. Distinguish live observations, replay, and synthetic verifier examples. |
| VIII · Deliberate debt and lightweight governance | Use native Spec-Kit artifacts and evidence tied to the executed revision. Keep optional work and pending human acceptance visible. |

The pre-design and post-design checks pass without a constitutional exception. Live qualification remains part of the implementation stage.

## Project Structure

### Documentation

- [Research](research.md)
- [Data model](data-model.md)
- [CLI contract](contracts/runner-cli.md) and [comparison evidence contract](contracts/comparison-evidence.md)
- [Quickstart and validation](quickstart.md)

### Source and verification boundaries

| Area | Planned work |
| --- | --- |
| Entry point and supervisor | Extend `src/retry_lab/__main__.py`, `contracts.py`, and `runner.py` to select the fixture and admit scheduling to the broker comparison. Keep a shared worker and ownership lifecycle. |
| Booking and brokers | Reuse `store.py`, `scenarios/scheduling.py`, the checked-in A07 fixture, and the current broker adapters. The design uses the existing schema and topology. |
| Evidence and replay | Extend `trace.py`, `comparison_evidence.py`, and `report.py` with allowlisted fixture verification and scenario-specific typed proof. Use the exact validated published scheduling request for wire hashes and its canonical intent for pairing and readback comparisons. |
| Tests | Extend the existing CLI, supervisor, and v2 evidence tests. Add `tests/acceptance/test_scheduling_broker_comparison.py` for the matched four-trial workflow and the real checkpoint-omission capture. Keep existing live and archived regressions in place. |

**Structure decision.** Keep one package and one comparison path. Share transport causality and artifact integrity. Branch on scenario where fixture semantics, stored effects and report presentation differ.

## Design and validation order

1. Pin existing CLI outcomes, v1 and inventory v2 archived replay, and RabbitMQ A07–A09 as regression baselines. Add failing scenario-routing, source-integrity, and scheduling proof tests before extending the runtime.
2. Connect the A07 fixture to the shared four-slot runner. Verify the empty initial scope, the same booking and four allocation rows before and after recovery, and the expected return for each mode. Check a different wire timestamp representation separately from equivalent UTC booking intent. Exercise missing proof and independently attributable contradictions without losing valid observations.
3. From a clean reviewed revision, run both brokers in both modes, then exact-name reset and offline replay with byte-identical evidence. Run one real, protected JetStream scheduling trial in its own project using the test-only checkpoint omission. Reset and replay that capture with exit 2, the missing checkpoint identified, and the final outcome unknown. Use the base install for replay.
4. Run the full service-free suites with and without the comparison extra, the live acceptance suite, the starter unittest suite and both synthetic starter demos. Review hashes, navigation, visuals, privacy and known limits before the completion handoff. [Validation guide](quickstart.md)

## Flight Deck, walkthroughs and handoff

During Tasks, schedule the native requirements, task IDs, capabilities, and evidence mappings for this feature in the existing Flight Deck. Bind evidence to the clean revision and the exercised source bytes. Preserve Alpha and inventory captures and their original provenance. [Flight Deck guide](../../docs/internal/flight-deck/README.md) · [Walkthrough contract](../../tools/poc-docs/CONTRACT.md)

| Element | Planned inputs and verification |
| --- | --- |
| Functional | FR-001–FR-004 and FR-008 · Four live scheduling slots, exact booking and allocation readbacks, and A07–A09 and inventory regressions. |
| UX | FR-003, FR-005 and FR-006 · Scenario choice, useful progress, broker distinctions, verified and incomplete offline review. |
| Safety | FR-005 and FR-007 · Missing-proof status, source and artifact checks, ownership refusal, privacy, scoped reset and unrelated resource preservation. |
| Verification | FR-001–FR-008 · AC-01–AC-08 links to exact live, offline, or regression results with appropriate scope and hashes. |
| Training | FR-003, FR-005 and FR-006 · Source-traced scheduling walkthroughs and captured setup, inspection and recovery controls. |
| Readiness | FR-006–FR-008 · Clean-checkout procedure, pinned host and runtime, offline replay, acceptance and platform limits. |

Schedule a source-traced walkthrough per distinct required scheduling case and map preserved controls to their verified baseline guides. Group actual terminal controls by setup, inspection and recovery. Keep original captures and separate annotations with provenance, hashes, alt text, readability and privacy review. After integration, update the story and Persona indexes, developer as-built architecture and code walkthrough, runbook, video notes and product handoff. Include a short demo script and a synthetic team modification exercise. Verify the walkthrough catalog and the six generated Flight Deck elements, including navigation, source revisions, evidence applicability and the distinction between technical verification and human acceptance.

## Complexity Tracking

No constitutional exception is needed.

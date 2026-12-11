# Implementation Plan · Retry Lab Broker Comparison

**Branch** · `retry-lab-broker-comparison`  
**Date** · 2026-12-10  
**Spec** · [Clarified feature specification](spec.md)

## Summary

Add a local inventory comparison with four independent trials covering RabbitMQ and JetStream in naïve and protected modes. Run the existing post-commit, pre-acknowledgment fault in a shared supervisor and verify each trial through an independent PostgreSQL read. Give each broker its own adapter and record the native facts that identify real redelivery. Serve the new comparison and offline evidence through the existing CLI. Cross-broker scheduling follows this increment.

## Technical Context

| Area | Plan |
| --- | --- |
| Language and tools | CPython 3.11 and the existing `uv` lock workflow. Continue to declare Python 3.11+ and separately identify the qualified interpreter and host. |
| Dependencies | Keep the existing aio-pika, Psycopg, RabbitMQ and PostgreSQL selections. Add `nats-py==2.17.0` in an opt-in `broker-comparison` extra. Start NATS from the official `2.15.3-alpine` image family. Resolve the ARM64 digest, lock on CPython 3.11, and verify the combination during implementation. [Research](research.md) |
| Storage | Reuse the inventory fixture, PostgreSQL transaction and protection-mode isolation. Use a distinct owned destination and run ID per trial. The new comparison exports a v2 bundle with hashed trial manifests and observations. The reader continues to verify v1 bundles. |
| Interface | Add `start --profile broker-comparison` and `compare-brokers --project NAME --output DIRECTORY`. Keep inventory fixed for the new command. Existing `run`, `compare`, default `start`, `report`, and `reset` keep their current calling conventions. [CLI contract](contracts/runner-cli.md) |
| Target platform | A real local Docker engine on macOS ARM64 with all three services running on the project network. Run service-free CI on CPython 3.11. Record other live host results only after qualifying them. |
| Responsiveness and bounds | Flush useful progress before service calls and measure startup feedback against the existing 400 ms guideline where feasible. Use a 60-second readiness limit, 150-second hard limit per comparison trial and 15-second scoped teardown limit. Compare the recovery sequence and durable results. [Phase budgets](contracts/runner-cli.md#deadlines-and-incomplete-runs) |
| Scale and verification | One synthetic inventory request and one replacement worker per trial. Run the four trials sequentially. Keep the service-free tests, the real RabbitMQ tests, and both starter demos. Add focused JetStream tests and a real four-run acceptance test, plus an incomplete trial for offline replay. |
| Safety | Provision the three pinned images before the trial. Use generated local credentials, loopback host endpoints and the existing exact-project reset safeguards. Keep exports outside the checkout, exclude private values, and preserve recorded execution identity. |

## Constitution Check

| Principle | Design gate |
| --- | --- |
| I · Empathy and useful outcomes | Keep integration, application, and reviewer roles traceable to AC-01–AC-08. Keep named Persona and Support/Admin validation pending. |
| II · Predictable and accessible interaction | Show project, phase and per-trial status in text. Give the useful next action on a timeout. Require exact confirmation before reset and preserve independently known results. |
| III · Responsive behavior with honest measurement | Measure elapsed time from CLI invocation to the first useful flushed progress on the qualified local host. Record the command, environment, observed time, and any missed 400 ms target and user impact separately from readiness and recovery. |
| IV · Small core and explicit boundaries | Reuse one supervisor and PostgreSQL store. Keep broker-native facts in thin adapters. Keep the baseline install and v1 offline report usable without the comparison extra. |
| V · Meaningful verification | Write tests first. Use real broker delivery and an independent database connection for the four trials. Retain v1 compatibility regressions and reproduce from a reviewed checkout. |
| VI · Safe and truthful exploration | Use synthetic fixtures, an exact owned resource set, redacted evidence, and separate client acknowledgment attempts, broker confirmations, and database results. |
| VII · Repeatable demonstration and documentation | Provide the local [validation guide](quickstart.md). During implementation, add source-traced guides, reviewed captures, a demo script for a video of up to five minutes, a small team modification exercise, and as-built docs tied to the reviewed run. |
| VIII · Deliberate debt and lightweight governance | Use the specification and native task list as authoritative. Keep legacy evidence bound to its actual source. Advance human acceptance only with a recorded human decision. |

The Phase 1 CLI, data model, evidence and validation contracts were checked against these gates. The design requires no exception. Tests and qualification remain implementation work.

## Project Structure

### Documentation (this feature)

- [Research decisions](research.md)
- [Data model](data-model.md)
- [Local CLI and operational contract](contracts/runner-cli.md)
- [Four-run evidence contract](contracts/comparison-evidence.md)
- [Quickstart and validation](quickstart.md)

### Source Code (repository root)

| Area | Planned changes |
| --- | --- |
| Composition | Extend `compose.yaml`, `environment.py`, and `__main__.py` with an opt-in comparison profile and verified NATS readiness. |
| Production execution | Extend transport selection in `runner.py` and `contracts.py`. Add `transports/jetstream.py` alongside the aio-pika adapter. Use the same `Store`, inventory fixture and protection semantics across all four trials. |
| Evidence and replay | Extend the existing trace and report boundary with a v2 evidence format, typed broker facts, exact broker/mode slots and a version-aware reader. Reuse the existing artifact containment and verdict logic where valid. |
| Verification | Extend service-free tests for both versions and safety refusals. Add a live JetStream test and a live four-run comparison under `tests/acceptance/`. Keep RabbitMQ-only integration tests separate from the new profile. |

**Structure decision** · Keep one package. The supervisor uses common worker and proof steps, and the selected adapter provides publish, receive and acknowledgment behavior. Each adapter owns broker-specific isolation and captures native facts. The shared verifier checks those facts and the PostgreSQL readbacks in both live and offline reports. [Design decisions](research.md)

## Design and validation order

1. Preserve the existing RabbitMQ command outputs and prove v1 replay against retained bundles before extraction of shared checks. Add failing tests for optional environment selection, reset refusal, and the v2 reader.
2. Connect the comparison profile to an owned NATS service and qualify its publish receipt, durable consumer replacement, and explicit acknowledgment on the shared protected inventory trial. Isolate each trial in the store and the selected broker. Independently verify the seed in the fresh namespace before publishing. Hold the existing project operation lock through comparison and cleanup to protect the owned scope against concurrent lab reset.
3. Run all four cases. Compare the paired behavior per protection mode and verify the live and offline verdicts agree. Capture a separate test-owned incomplete JetStream slot using the v2 writer and verify its specific gap after teardown. Preserve results for valid trials even if a different trial is incomplete.
4. Complete source-linked training, qualification and the as-built handoff after the integrated proof. Keep the RabbitMQ scheduling case in the regression suite for the following increment.

## Flight Deck, walkthroughs and handoff

The active Flight Deck is mapped to this specification and its native task list. Add comparison evidence only after qualification and retain the separate source links of prior Alpha evidence. Keep implementation progress in native Tasks. [Flight Deck guide](../../docs/internal/flight-deck/README.md) · [Walkthrough contract](../../tools/poc-docs/CONTRACT.md)

| Element | Native requirements and planned verification |
| --- | --- |
| Functional | FR-001–FR-007 and AC-01–AC-04, AC-07. Bind to the four trials and independent inventory records. |
| UX | FR-001, FR-006, FR-008, FR-009 and AC-04–AC-06, AC-08. Exercise progress, readable verdicts, offline review and cleanup. |
| Safety | FR-003, FR-007, FR-009 and AC-06–AC-08. Verify missing-proof classification, ownership refusal, privacy and scoped reset. |
| Verification | FR-002–FR-008 and AC-01–AC-07. Bind live and offline results to exact execution source and scope hashes. |
| Training | FR-006, FR-008 and AC-04–AC-08. Add one source-traced walkthrough per required case and group captured CLI controls by setup, inspection and recovery. |
| Readiness | FR-001, FR-008, FR-009 and AC-05, AC-06, AC-08. Repeat from the reviewed checkout, verify pins, and document limitations. |

Tasks should project AC-01–AC-08 into the existing walkthrough catalog with native story and requirement links, setup and launch, synthetic samples, recovery, and cleanup. Review privacy, alt text and readability. Keep original captures and separate annotations. Plan to inspect the six dashboard outputs and link the actual results and source revision without inferring acceptance. Update the as-built architecture, code walkthrough, Persona trace and video notes from executed evidence.

## Complexity Tracking

No constitutional exception is needed.

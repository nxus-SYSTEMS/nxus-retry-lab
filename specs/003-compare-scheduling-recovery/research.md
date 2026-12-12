# Research · Cross-broker scheduling recovery

1. **Decision · Extend the shared comparison.** Add `--scenario {inventory,scheduling}` to `compare-brokers` and default it to inventory. Normalize implicit and explicit inventory to the existing invocation and evidence shape. Use the same project profile and pass the selection to the shared runner.

   **Rationale.** The existing RabbitMQ-only `compare` command already uses `--scenario` to select inventory or scheduling. An explicit scheduling choice fits the four-trial command while retaining every existing inventory invocation and the RabbitMQ-only commands.

   **Alternatives considered.** A second comparison command would duplicate interface and operating instructions. Changing the default would change established inventory runs. [Current CLI](../../src/retry_lab/__main__.py) · [Inventory command contract](../002-compare-broker-recovery/contracts/runner-cli.md)

2. **Decision · Reuse the existing booking transaction and infrastructure.** Use the A07 fixture, empty scheduling seed, fixed 30-minute UTC slot, capacity constraints, and protected receipts and results in the existing store. Admit scheduling to JetStream only in the scoped broker comparison. Run four sequential trials, each with a fresh run ID and queue or stream and durable consumer.

   **Rationale.** The existing scheduling transaction and independent readback already expose the appointment, allocations, receipts, operation result and conflicts. The qualified local profile already supplies both transports and the same PostgreSQL instance. The experiment can attribute the difference to the existing protection modes while preserving the booking rules.

   **Alternatives considered.** A separate worker path, schema migration, or additional broker would introduce behavior outside the agreed trial. [Scheduling fixture](../../scenarios/scheduling.json) · [Store readback](../../src/retry_lab/store.py) · [Qualified inventory runtime](../../evidence/broker-comparison/phase-9/qualification.json)

3. **Decision · Add a scheduling variant to v2 evidence.** Use `scenario` to select exact allowed fields and effect checks for each scenario. Keep inventory v2 shapes, provenance, and report rendering stable. Keep the v1 reader and writer. Bind scheduling fixture bytes to the recorded revision and retain source-drift checks through index publication.

   **Rationale.** The index, slot matrix, artifact references, causal events, exit meanings, and containment rules are already shared. Scheduling needs typed appointment and allocation proof, while the inventory verifier needs to keep its existing stock and reservation proof. Scheduling normalizes offset timestamps to UTC for intent comparison. Record the exact validated published request for wire hashing, then derive canonical intent separately for pairing and comparing booking rows.

   **Alternatives considered.** A v3 bundle or a standalone scheduling reader would duplicate format and integrity machinery. Permissive cross-scenario records could accept mismatched proof. Use the updated reader for new scheduling bundles. [Current v2 writer and validator](../../src/retry_lab/comparison_evidence.py) · [Current replay verifier](../../src/retry_lab/report.py) · [Fixture provenance](../../src/retry_lab/trace.py)

4. **Decision · Qualify the live failure path separately.** Use the existing test-only checkpoint omission path for one protected JetStream scheduling trial in its own project. Retain the incomplete bundle under the ordinary writer, then reset and replay it offline. Use a clearly labeled synthetic fixture with otherwise complete proof to verify an observed contradiction.

   **Rationale.** The approved acceptance example must exercise live scheduling and identify the missing checkpoint without inferring the booking outcome. The existing inventory test provides a working isolation, export, and cleanup pattern. The synthetic contradiction check verifies a different verdict branch.

   **Alternatives considered.** A synthetic missing-proof exercise paired with the real inventory capture is explicitly deferred. A public fault switch would expose intentionally incomplete evidence generation as part of the normal workflow. [Approved clarification](spec.md#clarifications) · [Live inventory checkpoint omission](../../tests/acceptance/test_broker_comparison.py)

5. **Decision · Retain the qualified local stack and bounds.** Use the locked base and broker-comparison installs with CPython 3.11, Git, local Docker/Compose, and the existing ARM64 image digests. Keep the existing readiness, trial, cleanup, and reset budgets. Pre-provision images with the documented local workflow.

   **Rationale.** The existing lock and pins already qualified the two transports, local startup, scoped teardown, and replay. The scheduling experiment needs comparable bounded failure conditions and no new dependency.

   **Alternatives considered.** Runtime upgrades, other live host targets, and throughput or latency benchmarking would widen qualification without advancing the agreed scheduling proof. [Locks and dependencies](../../pyproject.toml) · [Image definitions](../../compose.yaml) · [Image provisioning](../../docs/demo-runbook.md#compare-rabbitmq-and-jetstream) · [Phase budgets](../002-compare-broker-recovery/contracts/runner-cli.md#deadlines-and-incomplete-runs)

## Implementation baseline · 2026-12-12

At `b6c177c`, CPython 3.11.13 passed all 48 trace/report tests with the locked base dependencies and the NATS client absent. The table records that base-only replay. The locked comparison extra loaded JetStream with `nats-py==2.17.0`. Docker Desktop responded through a local Unix-socket context, and all three pinned image digests resolved to Linux ARM64 images. Use the same checkout for start and exact-name reset, with a fresh output below an existing external parent. [Image pins](../../compose.yaml) · [Local workflow](../../docs/demo-runbook.md#compare-rabbitmq-and-jetstream)

| Archived proof | Replayed verdict | Exit | Index SHA-256 |
| --- | --- | --- | --- |
| [RabbitMQ scheduling v1](../../evidence/scheduling/comparison.json) | verified | 0 | `a1d562646e224378e9515f8b9b10c27fcd28488eb8c737cfcc42f0534faeb2f8` |
| [RabbitMQ inventory v1](../../evidence/inventory/comparison.json) | verified | 0 | `11d61bea4e3b6e9d8129ebf7aeaf6b70964711ded939e764299fd4825a9ab40d` |
| [Cross-broker inventory v2 complete](../../evidence/broker-comparison/phase-9/complete/comparison.json) | verified | 0 | `967fddfe399051a8e025a039ec18ba7470ce8f225a9baeeea4144e8b3bbcec7c` |
| [Cross-broker inventory v2 incomplete](../../evidence/broker-comparison/phase-9/incomplete/comparison.json) | incomplete | 2 | `030b35b5befb4389345493759e713648c1de79be9a6278b13b5ee05b941ccbed` |

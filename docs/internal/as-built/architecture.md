# As-built architecture

## Cross-broker scheduling recovery

Reviewed 2026-12-12 against clean runtime revision ``4c593592dfba1f42a5be6eb7f2134744e88dcafe``. The scheduling selector reuses the owned three-service profile, the shared comparison lock and supervisor, and one PostgreSQL booking store. [Clean qualification](../../../evidence/scheduling-broker-comparison/qualification.json) · [Supervisor](../../../src/retry_lab/runner.py)

```mermaid
sequenceDiagram
    participant S as Supervisor
    participant B as Selected message broker
    participant W as Original worker
    participant P as PostgreSQL
    participant R as Replacement worker
    S->>P: Independently read empty trial scope
    S->>B: Publish the A07 envelope once
    B->>W: Deliver original message
    W->>P: Commit the appointment and allocations
    W-->>S: Park after commit before acknowledgment
    S->>P: Independently read the parked booking
    S-->>W: Stop the parked worker and confirm exit
    B->>R: Redeliver the matching envelope
    R->>P: Apply capacity rules or return the saved result
    R->>B: Attempt acknowledgment
    S->>P: Independently read the recovered booking
```

Each run has a distinct PostgreSQL namespace and broker destination. RabbitMQ supplies its redelivery flag for the run queue. JetStream matches the accepted stream sequence and durable consumer and advances the delivery count. Both modes retain one appointment and the same four allocation rows. Protected replay returns the committed appointment ID and naïve replay returns ``resource_conflict``. [Booking transaction](../../../src/retry_lab/store.py) · [Four live slots](../../../evidence/scheduling-broker-comparison/complete/report.md)

The v2 writer binds the exact published bytes to the delivery digests and uses canonical scheduling intent for comparisons. Independent PostgreSQL readbacks establish the committed effect. The offline reader validates the index, manifests, trace references and recorded report, then recomputes the verdict. The deliberate JetStream checkpoint omission retains the attributable prefix with an unknown final effect. Showing another comparison or operating system requires another qualification. [Evidence writer](../../../src/retry_lab/comparison_evidence.py) · [Offline verifier](../../../src/retry_lab/report.py) · [Real partial capture](../../../evidence/scheduling-broker-comparison/incomplete/report.md)

Broker comparison reviewed on 2026-12-11 against clean execution revision `50c8c182b5079931e1516a3a2df5eb8a4fdc813f`. The follow-up records the cold NATS pull, four inventory trials, scoped reset and offline replay. [Follow-up qualification](../../../evidence/broker-comparison/follow-up/qualification.json) · [Original qualification](../../../evidence/broker-comparison/qualification.json)

Reviewed on 2026-12-10 against clean execution revision `9425cabb99d1cda3738346fcef20d8e5d617b65f`. The A10 record binds the clean-checkout comparisons, scoped reset, and offline reports to that revision. [Clean-checkout evidence](../../../evidence/qualification/clean-checkout.json)

## Broker comparison components and ownership

The opt-in `broker-comparison` profile adds a NATS JetStream service and data volume on the existing owned Compose network. `LabEnvironment` verifies the resource inventory and loopback bindings, then probes AMQP, PostgreSQL and authenticated JetStream account info. Monitoring stays inside the NATS container. A per-project lock covers comparison readiness, the four trials, cleanup and export. Exact-name reset removes the owned Docker scope. Evidence stays outside the checkout. [Environment adapter](../../../src/retry_lab/environment.py) · [Profiles and pinned images](../../../compose.yaml)

`run_broker_comparison` runs four separate inventory slots over the same request, PostgreSQL schema and supervised worker path. RabbitMQ uses a run-scoped durable classic queue and a manual-ack consumer. JetStream uses a run-scoped file-backed stream with a named, explicit-ack pull consumer. The JetStream replacement binds the existing durable after the original worker exits. The same stream sequence and delivery counts 1 then 2 identify the redelivery, while RabbitMQ supplies its redelivery flag after the connection closes. Each broker records one accepted publisher call per trial. [Shared supervisor](../../../src/retry_lab/runner.py) · [RabbitMQ transport](../../../src/retry_lab/transports/rabbitmq.py) · [JetStream transport](../../../src/retry_lab/transports/jetstream.py)

The worker commits through `Store` and reports over a private pipe. The supervisor reads independent PostgreSQL snapshots at the start, while the original worker is parked after commit, and after replacement. Protected mode retains one effect and returns the original result. Naïve mode commits two effects across the same two deliveries. The replacement acknowledgment attempt and any broker confirmation are separate observations. The clean capture recorded confirmation for JetStream and unknown receipt for RabbitMQ. [Store](../../../src/retry_lab/store.py) · [Clean four-slot report](../../../evidence/broker-comparison/complete/report.md)

The runner checks checkout identity before and after fixture loading and immediately before publishing the evidence index. An export-time source change leaves the trial observations intact and makes the comparison diagnostic. The verifier checks protected return identity even when the independently observed stock is wrong. [Evidence contract](../../../specs/002-compare-broker-recovery/contracts/comparison-evidence.md)

### Broker comparison data flow

```mermaid
flowchart LR
    CLI["retry-lab CLI"]
    Env["LabEnvironment and project lock"]
    S["Shared supervisor"]
    W["Original and replacement workers"]
    Out["Contained v2 evidence bundle"]
    R["Offline reader"]
    subgraph Lab["Owned local Compose project"]
        MQ["RabbitMQ durable queue"]
        JS["JetStream file stream and named durable"]
        PG["PostgreSQL run namespace"]
    end
    CLI -->|start and reset| Env
    CLI -->|compare-brokers| S
    CLI -->|report| R
    Env -->|verify and manage| Lab
    S -->|one accepted publish per trial| MQ
    S -->|one accepted publish per trial| JS
    S -->|spawn, observe and confirm exit| W
    S -->|independent readbacks| PG
    W <-->|receive and settle| MQ
    W <-->|receive and settle| JS
    W -->|transaction| PG
    S -->|write observations and hashes| Out
    R -->|validate and recompute verdict| Out
```

Each trial selects one broker adapter. The reader validates the contained artifact hashes and attribution before recomputing the four-slot verdict. It reads both v1 Alpha and v2 comparison bundles after teardown, and the base locked installation can perform v2 replay without NATS. The checkpoint-loss trial retains the observed prefix with an unknown final effect. [v2 writer](../../../src/retry_lab/comparison_evidence.py) · [Offline reader](../../../src/retry_lab/report.py) · [Partial recorded replay](../../../evidence/broker-comparison/incomplete/report.md)

## Alpha components and ownership

- The `retry-lab` CLI routes `start` and `reset` to the environment adapter, `run` and `compare` to the supervisor, and `report` to the offline reader. The supervisor runs both protection modes with the same fixture and fault in separate run namespaces. [Command and code map](code-walkthrough.md)
- `LabEnvironment` uses the selected local Unix-socket Docker context, pins the service images, checks ownership, and probes the loopback AMQP and PostgreSQL endpoints. The project owns its network and volumes. The environment adapter supplies disposable credentials from a private, ignored per-project file. [Environment adapter](../../../src/retry_lab/environment.py) · [Compose profile](../../../compose.yaml)
- Each run has a durable classic RabbitMQ queue and PostgreSQL rows keyed by run ID. A supervised worker registers a consumer with prefetch one and uses explicit acknowledgment or terminal rejection. RabbitMQ supplies the redelivery flag and channel-scoped delivery tag. The application decodes the original envelope and preserves its event and operation identities. [Transport](../../../src/retry_lab/transports/rabbitmq.py) · [Envelope contract](../../../src/retry_lab/contracts.py)
- The store owns business writes and durable identity. In protected mode the receipt, stable result and any business effect commit together in one outer transaction. The receipt key uses run, logical consumer and event ID. The operation key uses run, operation type and operation ID. Equivalent requests reuse the result. Changed semantics under a reused key roll back tentative writes before a separate diagnostic commits and the worker requests terminal rejection. Naïve mode applies the same capacity rules independently to each delivery. [Transaction and claim code](../../../src/retry_lab/store.py)

### Component diagram

```mermaid
flowchart TB
    CLI["retry-lab CLI"]
    Env["LabEnvironment"]
    Runner["Supervisor and evidence writer"]
    Worker["Spawned worker"]
    Reader["Offline report reader"]
    Out["Comparison index, manifests, traces and report"]
    Lab["Owned local Compose project"]
    MQ["RabbitMQ run queue"]
    PG["PostgreSQL run rows"]

    CLI -->|start and reset| Env
    CLI -->|run and compare| Runner
    CLI -->|report| Reader
    Env -->|manage| Lab
    Lab --- MQ
    Lab --- PG
    Runner -->|publish once| MQ
    Runner -->|spawn and observe over pipe| Worker
    Runner -->|independent read-only snapshots| PG
    Worker <-->|receive and settle| MQ
    Worker -->|apply delivery transaction| PG
    Runner -->|write| Out
    Reader -->|verify files and recompute effects| Out
```

The supervisor observes the worker over a private process pipe and reads committed rows over a separate PostgreSQL connection. The offline path reads the exported files and works after the project is removed.

## Exercised failure boundaries

In the postcommit comparison, the first worker parks after the outer transaction commits and before acknowledgment. The supervisor confirms a routed persistent publish, records the first delivery and checkpoint, and reads committed rows before stopping the worker. It confirms the process exit before spawning the replacement. The replacement receives the same event, operation and body from the broker with the redelivery flag set.

```mermaid
sequenceDiagram
    participant S as Supervisor
    participant Q as RabbitMQ
    participant W1 as First worker
    participant P as PostgreSQL
    participant W2 as Replacement worker

    S->>Q: Publish once with mandatory routing
    Q-->>S: Positive publisher confirmation
    S->>W1: Spawn and await readiness
    Q->>W1: Deliver original bytes
    W1->>P: Apply delivery in outer transaction
    P-->>W1: Commit returns
    W1-->>S: Report commit, result and checkpoint then park
    S->>P: Read committed snapshot at checkpoint
    S->>W1: Force-stop parked worker and confirm exit
    S->>W2: Spawn and await readiness
    Q->>W2: Redeliver original bytes with broker flag
    W2->>P: Apply or replay result and commit
    W2-->>S: Report outer commit and result
    W2->>Q: Attempt acknowledgment
    W2-->>S: Report acknowledgment attempt
    S->>P: Read committed snapshot after recovery
```

- **A01–A02.** The first commit left stock 9 and one reservation in each leg. Naïve redelivery left stock 8 and two reservations. Protected redelivery left stock 9 and returned the original reservation ID with one durable reservation. [Inventory comparison](../../../evidence/inventory/comparison.json)
- **A03–A06.** The protected flow accepted a fresh intent, preserved the original effect across both kinds of identity conflict, and continued with a valid delivery. At the A05 precommit barrier the first worker had staged the protected writes. Readback after its observed exit and before restart showed stock 10 with zero receipts, results or reservations. Redelivery recovered one effect. In A06 two independent workers with fresh events for one intent returned the same result, with two receipts and one reservation. [Inventory identity evidence](../../../evidence/inventory/identity-verification.json)
- **A07–A09.** The original appointment and four allocations survived recovery in both modes. The naïve retry returned `resource_conflict`. The protected retry returned the original appointment ID. Capacity uses the resource identity and aligned UTC slot within the run, including across locations. Both modes preserved the winning allocation set in each contested-resource case and accepted the adjacent slot. A booking savepoint rolls back the losing appointment and its allocations before the outer transaction can save a refusal. A changed slot under a reused operation ID produced a terminal identity conflict. [Scheduling comparison](../../../evidence/scheduling/comparison.json) · [Capacity and identity evidence](../../../evidence/scheduling/capacity-verification.json)
- **A10.** The test-only hook withheld the supervisor's checkpoint observation with a real worker and live services. The run timed out and retained its partial evidence without an independent readback. After the scoped reset, the offline reader verified both complete comparisons and returned exit `2` for the incomplete bundle. [Clean-checkout evidence](../../../evidence/qualification/clean-checkout.json) · [Incomplete comparison](../../../evidence/qualification/incomplete/comparison.json)

## Operational limits

An Alpha RabbitMQ acknowledgment attempt has an unknown broker receipt. An ambiguous publish ends the run without another publish. The supervisor records timeout or missing evidence as incomplete and preserves any captured observations. The offline reader checks artifact hashes, causal order and independent readbacks. Its three outcomes distinguish verified results, observed contradictions and missing proof. [Report verifier](../../../src/retry_lab/report.py) · [Evidence contract](../../../specs/001-retry-recovery-lab/contracts/message-evidence.md)

Exact-name reset verifies the owned scope and removes its containers, network and volumes. Exported evidence lives in fresh directories outside the checkout and stays available after reset. The Alpha scheduling cases use RabbitMQ. The clean four-slot inventory capture covers the local macOS ARM64 host and the pinned single-node broker and store containers. The 30-second JetStream acknowledgment wait is a configured recovery condition. [Comparison phase limits](../../../specs/002-compare-broker-recovery/contracts/runner-cli.md#deadlines-and-incomplete-runs) [Demo runbook](../../demo-runbook.md) · [Product decisions](../../product/decisions.md)

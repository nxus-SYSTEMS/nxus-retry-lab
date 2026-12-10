# As-built architecture

Reviewed on 2026-12-10 against clean execution revision `9425cabb99d1cda3738346fcef20d8e5d617b65f`. The A10 record binds the clean-checkout comparisons, scoped reset, and offline reports to that revision. [Clean-checkout evidence](../../../evidence/qualification/clean-checkout.json)

## Components and ownership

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

A client acknowledgment attempt has an unknown broker receipt in this lab. An ambiguous publish ends the run without another publish. The supervisor records timeout or missing evidence as incomplete and preserves any captured observations. The offline reader checks artifact hashes, causal order and independent readbacks. Its three outcomes distinguish verified results, observed contradictions and missing proof. [Report verifier](../../../src/retry_lab/report.py) · [Evidence contract](../../../specs/001-retry-recovery-lab/contracts/message-evidence.md)

Exact-name reset verifies the owned scope and removes its containers, network and volumes. Exported evidence lives in fresh directories outside the checkout and stays available after reset. The verified scope is the local synthetic lab with one broker and one transactional store. [Demo runbook](../../demo-runbook.md) · [Product decisions](../../product/decisions.md)

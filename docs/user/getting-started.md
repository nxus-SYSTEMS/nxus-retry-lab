# Getting started

## Cross-broker scheduling

[Run the scheduling comparison](walkthroughs/scheduling-ac-04-four-slot-report.md), then follow the [shared checkpoint](walkthroughs/scheduling-ac-01-shared-checkpoint.md), [protected recovery](walkthroughs/scheduling-ac-02-protected-recovery.md) and [naïve control](walkthroughs/scheduling-ac-03-naive-control.md). After scoped reset, use [offline review](walkthroughs/scheduling-ac-06-offline-review.md). Compare the [real missing checkpoint](walkthroughs/scheduling-ac-07-incomplete-trial.md) and [synthetic contradiction](walkthroughs/scheduling-ac-07-observed-contradiction.md) to see why they produce different verdicts.

The existing [capacity contention](walkthroughs/a08-resource-contention.md), [changed-slot identity](walkthroughs/a09-changed-slot.md) and [inventory replay](walkthroughs/ac-05-offline-review.md) guides cover the preserved baseline cases. [Qualification](../../evidence/scheduling-broker-comparison/qualification.json)

Use a reviewed local checkout, CPython 3.11, and a project you can reset from the same checkout. The opt-in broker comparison uses RabbitMQ, NATS JetStream, and PostgreSQL. The Alpha inventory and scheduling cases use RabbitMQ and PostgreSQL. [Comparison quickstart](../demo-runbook.md#compare-rabbitmq-and-jetstream) · [Alpha setup](../demo-runbook.md#prepare-the-worktree-and-local-images)

## Inventory broker comparison

| Workflow | Cases |
| --- | --- |
| Witness recovery | [AC-01 · Shared checkpoint](walkthroughs/ac-01-shared-checkpoint.md) · [AC-02 · Protected recovery](walkthroughs/ac-02-protected-recovery.md) · [AC-03 · Naïve control](walkthroughs/ac-03-naive-control.md) · [AC-04 · Four-slot report](walkthroughs/ac-04-four-slot-report.md) |
| Review and reset | [AC-05 · Offline review](walkthroughs/ac-05-offline-review.md) · [AC-06 · Incomplete trial](walkthroughs/ac-06-incomplete-trial.md) · [AC-07 · Contradiction](walkthroughs/ac-07-contradiction.md) · [AC-08 · Scoped reset](walkthroughs/ac-08-scoped-reset.md) |

## Alpha walkthroughs

| Workflow | Cases |
| --- | --- |
| Inventory redelivery | [A01 · Naïve negative control](walkthroughs/a01-inventory-negative-control.md) · [A02 · Protected replay](walkthroughs/a02-protected-replay.md) |
| Inventory identity and concurrency | [A03 · Fresh intent](walkthroughs/a03-fresh-intent.md) · [A04 · Identity conflict](walkthroughs/a04-identity-conflict.md) · [A05 · Rollback](walkthroughs/a05-rollback.md) · [A06 · Operation race](walkthroughs/a06-operation-race.md) |
| Scheduling | [A07 · Replay](walkthroughs/a07-scheduling-replay.md) · [A08 · Capacity contention](walkthroughs/a08-resource-contention.md) · [A09 · Changed slot](walkthroughs/a09-changed-slot.md) |
| Evidence and recovery | [A10 · Clean checkout and offline report](walkthroughs/a10-clean-checkout-evidence.md) · [Recovery](recovery.md) |

See the [command control captures](walkthroughs/controls.md) for help, evidence inspection, and scoped reset. These are recorded terminal excerpts. The [walkthrough catalog](walkthroughs/catalog.json) links each case to its requirement and retained evidence.

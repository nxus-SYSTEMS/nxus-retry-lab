# Getting started

Use a reviewed local checkout and CPython 3.11. Set up the locked dependencies and the two pinned Docker images, then start a project you can reset from the same checkout. [Demo runbook](../demo-runbook.md)

| Workflow | Cases |
| --- | --- |
| Inventory redelivery | [A01 · Naïve negative control](walkthroughs/a01-inventory-negative-control.md) · [A02 · Protected replay](walkthroughs/a02-protected-replay.md) |
| Inventory identity and concurrency | [A03 · Fresh intent](walkthroughs/a03-fresh-intent.md) · [A04 · Identity conflict](walkthroughs/a04-identity-conflict.md) · [A05 · Rollback](walkthroughs/a05-rollback.md) · [A06 · Operation race](walkthroughs/a06-operation-race.md) |
| Scheduling | [A07 · Replay](walkthroughs/a07-scheduling-replay.md) · [A08 · Capacity contention](walkthroughs/a08-resource-contention.md) · [A09 · Changed slot](walkthroughs/a09-changed-slot.md) |
| Evidence and recovery | [A10 · Clean checkout and offline report](walkthroughs/a10-clean-checkout-evidence.md) · [Recovery](recovery.md) |

See the [command control captures](walkthroughs/controls.md) for help, evidence inspection, and scoped reset. These are recorded terminal excerpts. The [walkthrough catalog](walkthroughs/catalog.json) links each case to its requirement and retained evidence.

# nxus-retry-lab

A headless local lab for reproducing a worker crash after a PostgreSQL commit and before a RabbitMQ acknowledgment. Compare naïve redelivery with protected replay and check the durable results through an independent database connection.

## Start and review

- [Local setup, run, reset, and offline review](docs/demo-runbook.md)
- [Ten case walkthroughs and command controls](docs/user/getting-started.md)
- [Recovery and scoped cleanup](docs/user/recovery.md)
- [Inventory evidence](evidence/inventory/report.md), [scheduling evidence](evidence/scheduling/report.md), and [clean-checkout reproduction](evidence/qualification/clean-checkout.json)
- [Producer script and capture cues](media/shot-list.md)
- [Acknowledgments and design references](ACKNOWLEDGMENTS.md)

The live suite was exercised on macOS ARM64 with CPython 3.11 and the two pinned local Docker images. The offline reader can inspect retained evidence after teardown.

## Project documents

- [Specification](specs/001-retry-recovery-lab/spec.md), [design plan](specs/001-retry-recovery-lab/plan.md), and [native task list](specs/001-retry-recovery-lab/tasks.md)
- [Architecture](docs/internal/as-built/architecture.md) and [code walkthrough](docs/internal/as-built/code-walkthrough.md)
- [Product stories](docs/product/user-stories.md), [Persona and test trace](docs/internal/persona-story-test-index.md), and [decisions](docs/product/decisions.md)
- [Flight Deck](docs/internal/flight-deck/README.md), [development setup](docs/internal/development.md), and [local Git guard](docs/internal/security.md)
- [Backlog](docs/product/backlog.md), [roadmap](docs/product/roadmap.md), [work increment](docs/product/sprint-planning.md), and [review handoff](docs/product/next-steps.md)

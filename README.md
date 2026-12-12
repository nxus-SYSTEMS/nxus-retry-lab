# nxus-retry-lab

A headless local lab for reproducing a worker crash after a PostgreSQL commit and before the worker acknowledges delivery. Compare RabbitMQ and NATS JetStream across naïve and protected inventory and scheduling runs, then check the committed results through an independent database connection.

## Start and review

- [Scheduling comparison setup](docs/demo-runbook.md#compare-scheduling-on-rabbitmq-and-jetstream), [four-trial report](evidence/scheduling-broker-comparison/complete/report.md), and [real incomplete trial](evidence/scheduling-broker-comparison/incomplete/report.md).

- [Local setup, run, reset, and offline review](docs/demo-runbook.md)
- [Inventory broker comparison setup](docs/demo-runbook.md#compare-rabbitmq-and-jetstream) and [recorded four-run result](evidence/broker-comparison/complete/report.md)
- [Case walkthroughs and command controls](docs/user/getting-started.md)
- [Recovery and scoped cleanup](docs/user/recovery.md)
- [Inventory evidence](evidence/inventory/report.md), [scheduling evidence](evidence/scheduling/report.md), and [clean-checkout reproduction](evidence/qualification/clean-checkout.json)
- [Broker comparison demo script](docs/internal/video-notes.md#broker-comparison-demo-script) and [Alpha producer script and capture cues](media/shot-list.md)
- [Acknowledgments and design references](ACKNOWLEDGMENTS.md)

The broker comparison was exercised with CPython 3.11.13 on macOS ARM64 using three pinned local Docker images. Retained reports can be verified after teardown without the optional NATS client. [Clean qualification](evidence/broker-comparison/qualification.json)

## Project documents

- Broker comparison [specification](specs/002-compare-broker-recovery/spec.md), [design plan](specs/002-compare-broker-recovery/plan.md), and [native tasks](specs/002-compare-broker-recovery/tasks.md)
- Alpha [specification](specs/001-retry-recovery-lab/spec.md), [design plan](specs/001-retry-recovery-lab/plan.md), and [native tasks](specs/001-retry-recovery-lab/tasks.md)
- [Architecture](docs/internal/as-built/architecture.md) and [code walkthrough](docs/internal/as-built/code-walkthrough.md)
- [Product stories](docs/product/user-stories.md), [Persona and test trace](docs/internal/persona-story-test-index.md), and [decisions](docs/product/decisions.md)
- [Flight Deck](docs/internal/flight-deck/README.md), [development setup](docs/internal/development.md), and [local Git guard](docs/internal/security.md)
- [Backlog](docs/product/backlog.md), [roadmap](docs/product/roadmap.md), [work increment](docs/product/sprint-planning.md), and [review handoff](docs/product/next-steps.md)

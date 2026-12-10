# Local Alpha review

Reviewed 2026-12-10. The integrated lab qualified on clean source `15772f7664d7c6c2379a2f0809b01a95932b2aae`. The implementation is on the local `retry-lab-alpha` branch for review.

- Reproduce both comparisons from the [runbook](../demo-runbook.md), then review the [ten walkthroughs](../user/getting-started.md) and [integrated test record](../../evidence/qualification/final-review.json).
- Review the [local Flight Deck](../internal/flight-deck/README.md) and its [snapshot review](../../evidence/qualification/flight-deck-review.json). All eleven requirements have local verification evidence. Human acceptance remains pending.
- Use the [producer package](../internal/video-notes.md) to prepare a recording or run the synthetic fixture exercise in the runbook.

The tested live host is macOS ARM64 with CPython 3.11. Hosted CI, further host qualification, and named Persona and Support/Admin validation remain deferred. [Backlog](backlog.md) · [Roadmap](roadmap.md) · [Native tasks](../../specs/001-retry-recovery-lab/tasks.md)

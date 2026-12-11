# Retry Lab review

## Broker comparison

The Stage 6 inventory handoff records the clean execution at `087694e38054` on macOS ARM64 with CPython 3.11.13. Use the same post-commit, pre-acknowledgment crash for both brokers. [Qualification record](../../evidence/broker-comparison/qualification.json)

- Reproduce the four runs and perform exact-name reset, then replay the retained comparison without broker services. [Quickstart](../../specs/002-compare-broker-recovery/quickstart.md) · [Complete comparison](../../evidence/broker-comparison/complete/report.md)
- Review the real JetStream trial missing its checkpoint and trace the launch, readbacks, and reset through the documented cases. [Incomplete replay](../../evidence/broker-comparison/incomplete/report.md) · [Walkthroughs](../user/getting-started.md) · [Local Flight Deck](../internal/flight-deck/README.md)
- Compare the remaining limits against the next increment. Cross-broker scheduling will check the same appointment and resource allocations after replay. Named Persona and Support/Admin acceptance, other live host platforms, and optional CLI refinements remain pending. [Roadmap](roadmap.md) · [Native tasks](../../specs/002-compare-broker-recovery/tasks.md)

## Alpha review

Reviewed 2026-12-10. The Convergence implementation passed a clean checkout of `b47026e3970ffdc40074c00310d451b15079a17a` on CPython 3.11.13. Review the Alpha on `main` or at the [`v0.1.0-alpha` milestone](../internal/milestones.md).

- Reproduce the standalone run and both comparisons with the [runbook](../demo-runbook.md). The clean result verifies both comparisons offline after scoped reset and retains the partial run's checkpoint diagnosis. [Convergence verification](../../evidence/qualification/convergence-verification.json)
- Use the [ten Alpha walkthroughs](../user/getting-started.md) and the [local Flight Deck](../internal/flight-deck/README.md) to review the proof. Human acceptance and named Persona validation remain pending.
- The [producer package](../internal/video-notes.md) links the newly recorded A08 run identities and the historical changed-slot result. [Scheduling scene evidence](../../evidence/qualification/scheduling-controls-a08.json)

The live verification host was macOS ARM64. Hosted CI covers the service-free suite. Qualification on other live host platforms and Support/Admin validation remain deferred. [Backlog](backlog.md) · [Roadmap](roadmap.md) · [Native tasks](../../specs/001-retry-recovery-lab/tasks.md)

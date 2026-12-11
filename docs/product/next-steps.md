# Alpha review

Reviewed 2026-12-10. The Convergence implementation passed a clean checkout of `b47026e3970ffdc40074c00310d451b15079a17a` on CPython 3.11.13. Review the Alpha on `main` or at the [`v0.1.0-alpha` milestone](../internal/milestones.md).

- Reproduce the standalone run and both comparisons with the [runbook](../demo-runbook.md). The clean result verifies both comparisons offline after scoped reset and retains the partial run's checkpoint diagnosis. [Convergence verification](../../evidence/qualification/convergence-verification.json)
- Use the [ten walkthroughs](../user/getting-started.md) and the [local Flight Deck](../internal/flight-deck/README.md) to review the proof. Human acceptance and named Persona validation remain pending.
- The [producer package](../internal/video-notes.md) links the newly recorded A08 run identities and the historical changed-slot result. [Scheduling scene evidence](../../evidence/qualification/scheduling-controls-a08.json)

The live verification host was macOS ARM64. Hosted CI covers the service-free suite. Qualification on other live host platforms and Support/Admin validation remain deferred. [Backlog](backlog.md) · [Roadmap](roadmap.md) · [Native tasks](../../specs/001-retry-recovery-lab/tasks.md)

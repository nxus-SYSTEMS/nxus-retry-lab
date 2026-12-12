# Retry Lab review

## Cross-broker scheduling review

The local ARM64 run qualified all four scheduling trials at clean revision `4c593592dfba1f42a5be6eb7f2134744e88dcafe`. After scoped reset, the complete comparison replayed as verified and the separate real JetStream capture identified the withheld checkpoint with the final effect unknown. The synthetic contradiction is available independently. [Qualification](../../evidence/scheduling-broker-comparison/qualification.json) · [Walkthroughs](../user/getting-started.md#cross-broker-scheduling)

The next Spec-Kit step is Converge when requested by the operator. Human review with the selected Personas and Support/Admin role remains pending. The standalone Option B missing-proof exercise, additional brokers or crash points, and broader host qualification remain deferred. [Native tasks](../../specs/003-compare-scheduling-recovery/tasks.md) · [Backlog](backlog.md)

## Broker comparison

The Stage 6 inventory handoff records the clean execution at `087694e38054` on macOS ARM64 with CPython 3.11.13. Use the same post-commit, pre-acknowledgment crash for both brokers. [Qualification record](../../evidence/broker-comparison/qualification.json)

The T042–T046 follow-up was verified 2026-12-10 from clean revision `10d80e823b41a535ff6d50f84a4f273044447162` with CPython 3.11.13 and local Docker Desktop on macOS ARM64. The four inventory slots verified live and again offline after exact-name reset. The original complete and incomplete bundles also replayed with all 14 recorded file hashes intact.

The first `retry-lab start --profile broker-comparison` emitted useful stderr after 375.7 ms. A separate start and exact-name reset emitted useful stderr after 26.2 and 27.0 ms, respectively. The first `retry-lab compare-brokers` emitted progress after 31.6 ms and completed in 63.5 s. These single-host samples measure feedback separately from readiness and recovery.

The locked setup installed the optional broker comparison dependencies in a fresh checkout. The documented pulls resolved all three Linux ARM64 image digests. Docker reused its NATS layers. A separate registry download into an empty temporary store verified the exact NATS manifest, config and all four layers. [Quickstart](../../specs/002-compare-broker-recovery/quickstart.md) · [Image setup](../demo-runbook.md#compare-rabbitmq-and-jetstream)

The T047–T050 follow-up used clean revision `50c8c182b5079931e1516a3a2df5eb8a4fdc813f` on a separate local ARM64 Docker engine. The documented pull downloaded the previously absent NATS image. All four trials verified after scoped reset, and the real checkpoint-loss capture replayed as incomplete. [Cold setup and runtime qualification](../../evidence/broker-comparison/follow-up/qualification.json) · [Complete capture](../../evidence/broker-comparison/follow-up/complete/report.md) · [Incomplete capture](../../evidence/broker-comparison/follow-up/incomplete/report.md)

The T051–T052 follow-up verified clean revision `cd06e4873ac9b259ae5ccaa8f1dec1f990c98aa4` on the existing local ARM64 Docker engine. All 46 live acceptance tests passed. The verifier matched the loaded fixture to the revision and the new complete and incomplete bundles replayed after teardown. [Current qualification](../../evidence/broker-comparison/phase-9/qualification.json)

- Reproduce the four runs and perform exact-name reset, then replay the retained comparison without broker services. [Quickstart](../../specs/002-compare-broker-recovery/quickstart.md) · [Complete comparison](../../evidence/broker-comparison/complete/report.md)
- Review the real JetStream trial missing its checkpoint and trace the launch, readbacks, and reset through the documented cases. [Incomplete replay](../../evidence/broker-comparison/incomplete/report.md) · [Walkthroughs](../user/getting-started.md) · [Local Flight Deck](../internal/flight-deck/README.md)
- Compare the remaining limits against the next increment. Cross-broker scheduling will check the same appointment and resource allocations after replay. Named Persona and Support/Admin acceptance, other live host platforms, and optional CLI refinements remain pending. [Roadmap](roadmap.md) · [Native tasks](../../specs/002-compare-broker-recovery/tasks.md)

## Alpha review

Reviewed 2026-12-10. The Convergence implementation passed a clean checkout of `b47026e3970ffdc40074c00310d451b15079a17a` on CPython 3.11.13. Review the Alpha on `main` or at the [`v0.1.0-alpha` milestone](../internal/milestones.md).

- Reproduce the standalone run and both comparisons with the [runbook](../demo-runbook.md). The clean result verifies both comparisons offline after scoped reset and retains the partial run's checkpoint diagnosis. [Convergence verification](../../evidence/qualification/convergence-verification.json)
- Use the [ten Alpha walkthroughs](../user/getting-started.md) and the [local Flight Deck](../internal/flight-deck/README.md) to review the proof. Human acceptance and named Persona validation remain pending.
- The [producer package](../internal/video-notes.md) links the newly recorded A08 run identities and the historical changed-slot result. [Scheduling scene evidence](../../evidence/qualification/scheduling-controls-a08.json)

The live verification host was macOS ARM64. Hosted CI covers the service-free suite. Qualification on other live host platforms and Support/Admin validation remain deferred. [Backlog](backlog.md) · [Roadmap](roadmap.md) · [Native tasks](../../specs/001-retry-recovery-lab/tasks.md)

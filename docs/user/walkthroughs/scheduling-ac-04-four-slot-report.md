# Run the four-slot scheduling comparison

Reviewed 2026-12-12 against clean execution revision ``4c593592dfba1f42a5be6eb7f2134744e88dcafe``. [Scheduling acceptance cases](../../../specs/003-compare-scheduling-recovery/spec.md) · [Qualification](../../../evidence/scheduling-broker-comparison/qualification.json)

## Arrange the workspace

**Step 0.** Use a reviewed CPython 3.11 checkout and the locked dependencies. Replay works with the base install. [Validation guide](../../../specs/003-compare-scheduling-recovery/quickstart.md)

## Launch the lab

**Step 1.** Start the owned profile and select the scheduling scenario. For a fresh live run, use the scheduling comparison workflow in the same checkout through reset. The example below uses retained or synthetic verification.

## Synthetic sample data

1. The shared booking uses an invented patient, provider, room and equipment at 14:00 UTC. [Scheduling fixture](../../../scenarios/scheduling.json)

## Run the case

**Step 2.** Follow the quickstart to run the command from a clean checkout, preserve the reported output, and reset by exact project name. Check each slot and the aggregate. Use RabbitMQ's redelivery flag and JetStream's stream sequence, consumer identity and delivery counts to distinguish the native observations.

```sh
.venv/bin/retry-lab report --input "evidence/scheduling-broker-comparison/complete"
```

![Recorded startup and comparison commands followed by four verified scheduling slots and each replacement status.](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-04.png)

## Completion and cleanup

**Effect:** Four verified slots and a verified aggregate compare booking effects under the same post-commit crash.

**Cleanup:** Preserve the bundle and its hashes. The offline report reads the retained files without restarting services.

## Known gaps and evidence

**Recovery:** Keep the evidence if results are incomplete. Review the named gap before starting another owned project. The recorded runs qualify the local ARM64 host. Named Persona and Support/Admin review remain pending. [Persona index](../../internal/persona-story-test-index.md)

## References

- [Case evidence](../../../evidence/scheduling-broker-comparison/complete/report.md)
- [Live scheduling acceptance](../../../tests/acceptance/test_scheduling_broker_comparison.py)
- [Evidence verifier](../../../src/retry_lab/report.py)

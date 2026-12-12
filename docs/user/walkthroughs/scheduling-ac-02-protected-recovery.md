# Verify protected booking recovery

Reviewed 2026-12-12 against clean execution revision ``4c593592dfba1f42a5be6eb7f2134744e88dcafe``. [Scheduling acceptance cases](../../../specs/003-compare-scheduling-recovery/spec.md) · [Qualification](../../../evidence/scheduling-broker-comparison/qualification.json)

## Arrange the workspace

**Step 0.** Use a reviewed CPython 3.11 checkout and the locked dependencies. Replay works with the base install. [Validation guide](../../../specs/003-compare-scheduling-recovery/quickstart.md)

## Launch the lab

**Step 1.** Match protected results to the witnessed booking rows. For a fresh live run, use the scheduling comparison workflow in the same checkout through reset. The example below uses retained or synthetic verification.

## Synthetic sample data

1. The shared booking uses an invented patient, provider, room and equipment at 14:00 UTC. [Scheduling fixture](../../../scenarios/scheduling.json)

## Run the case

**Step 2.** For both protected slots, compare the checkpoint appointment ID with the second application result and the recovered appointment row. Compare all four allocation records. Check the original worker exit, the native redelivery coordinates, the recorded acknowledgment attempt, and the separately reported broker receipt.

```sh
.venv/bin/retry-lab report --input "evidence/scheduling-broker-comparison/complete"
```

![RabbitMQ and JetStream protected results each show the same identifier as their recovered appointment and four allocations.](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-02.png)

## Completion and cleanup

**Effect:** Both replacements returned their own original appointment ID and left their four allocation records unchanged.

**Cleanup:** Preserve the bundle and its hashes. The offline report reads the retained files without restarting services.

## Known gaps and evidence

**Recovery:** Keep the evidence if results are incomplete. Review the named gap before starting another owned project. The recorded runs qualify the local ARM64 host. Named Persona and Support/Admin review remain pending. [Persona index](../../internal/persona-story-test-index.md)

## References

- [Case evidence](../../../evidence/scheduling-broker-comparison/complete/report.md)
- [Live scheduling acceptance](../../../tests/acceptance/test_scheduling_broker_comparison.py)
- [Evidence verifier](../../../src/retry_lab/report.py)

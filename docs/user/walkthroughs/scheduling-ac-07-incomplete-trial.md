# Review the real checkpoint omission

Reviewed 2026-12-12 against clean execution revision ``4c593592dfba1f42a5be6eb7f2134744e88dcafe``. [Scheduling acceptance cases](../../../specs/003-compare-scheduling-recovery/spec.md) · [Qualification](../../../evidence/scheduling-broker-comparison/qualification.json)

## Arrange the workspace

**Step 0.** Use a reviewed CPython 3.11 checkout and the locked dependencies. Replay works with the base install. [Validation guide](../../../specs/003-compare-scheduling-recovery/quickstart.md)

## Launch the lab

**Step 1.** Inspect the missing checkpoint in the retained JetStream trial. For a fresh live run, use the scheduling comparison workflow in the same checkout through reset. The example below uses retained or synthetic verification.

## Synthetic sample data

1. The shared booking uses an invented patient, provider, room and equipment at 14:00 UTC. [Scheduling fixture](../../../scenarios/scheduling.json)

## Run the case

**Step 2.** Use the real incomplete bundle after its test-owned project has been reset. Check the accepted publication, the first delivery, the observed original worker exit, and the initial independent snapshot. The checkpoint observation was deliberately withheld and the other three slots were left unstarted.

```sh
.venv/bin/retry-lab report --input "evidence/scheduling-broker-comparison/incomplete"
```

![Retained JetStream replay reports the checkpoint gap, incomplete verdict, and unknown committed effect.](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-07-incomplete.png)

## Completion and cleanup

**Effect:** Replay named the missing checkpoint and returned exit 2 with the final committed effect unknown.

**Cleanup:** Preserve the bundle and its hashes. The offline report reads the retained files without restarting services.

## Known gaps and evidence

**Recovery:** Keep the evidence if results are incomplete. Review the named gap before starting another owned project. The recorded runs qualify the local ARM64 host. Named Persona and Support/Admin review remain pending. [Persona index](../../internal/persona-story-test-index.md)

## References

- [Case evidence](../../../evidence/scheduling-broker-comparison/incomplete/report.md)
- [Live scheduling acceptance](../../../tests/acceptance/test_scheduling_broker_comparison.py)
- [Evidence verifier](../../../src/retry_lab/report.py)

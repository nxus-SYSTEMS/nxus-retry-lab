# Inspect a fully witnessed synthetic contradiction

Reviewed 2026-12-12 against clean execution revision ``4c593592dfba1f42a5be6eb7f2134744e88dcafe``. [Scheduling acceptance cases](../../../specs/003-compare-scheduling-recovery/spec.md) · [Qualification](../../../evidence/scheduling-broker-comparison/qualification.json)

## Arrange the workspace

**Step 0.** Use a reviewed CPython 3.11 checkout and the locked dependencies. Replay works with the base install. [Validation guide](../../../specs/003-compare-scheduling-recovery/quickstart.md)

## Launch the lab

**Step 1.** Run the labeled service-free verifier case. For a fresh live run, use the scheduling comparison workflow in the same checkout through reset. The example below uses retained or synthetic verification.

## Synthetic sample data

1. The shared booking uses an invented patient, provider, room and equipment at 14:00 UTC. [Scheduling fixture](../../../scenarios/scheduling.json)

## Run the case

**Step 2.** Run the named test from the base environment. It supplies complete synthetic evidence with a protected JetStream replay returning a different appointment ID. The test verifies that CLI replay reports the contradiction and then verifies that a separate damaged sibling does not erase it.

```sh
.venv/bin/python -m pytest -q tests/test_broker_comparison_evidence.py -k scheduling_complete_evidence
```

![Synthetic verifier proof shows a failed protected JetStream result with a different appointment ID and exit 1.](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-07-contradiction.png)

## Completion and cleanup

**Effect:** The complete synthetic comparison returned exit 1. The real checkpoint-omission capture is covered by its own walkthrough.

**Cleanup:** Keep the synthetic result separate from the two retained live captures.

## Known gaps and evidence

**Recovery:** Keep the evidence if results are incomplete. Review the named gap before starting another owned project. The recorded runs qualify the local ARM64 host. Named Persona and Support/Admin review remain pending. [Persona index](../../internal/persona-story-test-index.md)

## References

- [Case evidence](../../../evidence/scheduling-broker-comparison/synthetic-contradiction.json)
- [Live scheduling acceptance](../../../tests/acceptance/test_scheduling_broker_comparison.py)
- [Evidence verifier](../../../src/retry_lab/report.py)

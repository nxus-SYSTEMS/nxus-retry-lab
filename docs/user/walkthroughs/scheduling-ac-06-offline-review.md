# Replay the evidence after scoped reset

Reviewed 2026-12-12 against clean execution revision ``4c593592dfba1f42a5be6eb7f2134744e88dcafe``. [Scheduling acceptance cases](../../../specs/003-compare-scheduling-recovery/spec.md) · [Qualification](../../../evidence/scheduling-broker-comparison/qualification.json)

## Arrange the workspace

**Step 0.** Use a reviewed CPython 3.11 checkout and the locked dependencies. Replay works with the base install. [Validation guide](../../../specs/003-compare-scheduling-recovery/quickstart.md)

## Launch the lab

**Step 1.** Replay the retained index with the base dependencies. For a fresh live run, use the scheduling comparison workflow in the same checkout through reset. The example below uses retained or synthetic verification.

## Synthetic sample data

1. The shared booking uses an invented patient, provider, room and equipment at 14:00 UTC. [Scheduling fixture](../../../scenarios/scheduling.json)

## Run the case

**Step 2.** Use the complete bundle after the producing project has been reset. Run the report on the directory or its comparison index. Check ``recorded_replay``, four verified slots and exit 0. Compare the retained file hashes in the qualification record.

```sh
.venv/bin/retry-lab report --input "evidence/scheduling-broker-comparison/complete"
```

![Terminal excerpt shows a scoped reset and an offline scheduling report with verified status and exit 0.](../../../assets/ui/walkthroughs/scheduling/scheduling-ac-06.png)

## Completion and cleanup

**Effect:** The same report reproduced the verdict after reset in both locked profiles. The complete and incomplete bundle hashes remained intact.

**Cleanup:** Preserve the bundle and its hashes. The offline report reads the retained files without restarting services.

## Known gaps and evidence

**Recovery:** Keep the evidence if results are incomplete. Review the named gap before starting another owned project. The recorded runs qualify the local ARM64 host. Named Persona and Support/Admin review remain pending. [Persona index](../../internal/persona-story-test-index.md)

## References

- [Case evidence](../../../evidence/scheduling-broker-comparison/complete/report.md)
- [Live scheduling acceptance](../../../tests/acceptance/test_scheduling_broker_comparison.py)
- [Evidence verifier](../../../src/retry_lab/report.py)

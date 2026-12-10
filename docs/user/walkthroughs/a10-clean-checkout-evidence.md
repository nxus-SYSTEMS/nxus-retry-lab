# A10 · Reproduce a clean checkout and inspect evidence offline

[ST-04 and A10](../../../specs/001-retry-recovery-lab/spec.md) cover the reviewer and demo producer. The clean execution at `9425cabb99d1cda3738346fcef20d8e5d617b65f` completed both comparisons and then verified them offline. [Clean-checkout result](../../../evidence/qualification/clean-checkout.json)

## Arrange the workspace

**Step 0.** Use a separate worktree on a reviewed revision. Verify the worktree is clean, then use the pinned CPython 3.11 dependencies and two local images described in the runbook. Keep exports in the new temporary output directory. [Prepare the worktree](../../demo-runbook.md#prepare-the-worktree-and-local-images)

## Launch the lab

**Step 1.** In the prepared worktree, start the generated project and run the inventory and scheduling comparisons. Keep its ownership file in place. Run the checkpoint-loss acceptance test in the runbook with its evidence output set to the separate incomplete directory. The test uses its own local project. [Start and compare](../../demo-runbook.md#start-the-lab-and-run-both-comparisons) · [Checkpoint loss test](../../../tests/acceptance/test_rabbitmq_evidence.py)

## Synthetic sample data

1. The inventory fixture begins with stock 10 and requests one unit. [Inventory fixture](../../../scenarios/inventory.json)
2. The scheduling fixture requests one appointment and four capacity-one resource allocations. [Scheduling fixture](../../../scenarios/scheduling.json)
3. The separate incomplete run uses the inventory fixture but withholds the supervisor's checkpoint observation. The actual partial bundle contains a worker start and delivery and retains the incomplete result. [Incomplete trace](../../../evidence/qualification/incomplete/naive.jsonl)

## Run the case

**Step 2.** Reset the successful-run project with the exact name in both arguments, then pass each exported comparison directory to the offline reader.

```sh
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
uv run --locked retry-lab report --input "$REVIEW_OUT/inventory"
uv run --locked retry-lab report --input "$REVIEW_OUT/scheduling"
report_rc=0
uv run --locked retry-lab report --input "$REVIEW_OUT/incomplete" || report_rc=$?
test "$report_rc" -eq 2
```

For the completed runs, follow each leg's trace to its checkpoint, exit, replacement worker, broker redelivery, and independent before-and-after readback. The missing checkpoint in the other run leaves the committed outcome unknown. The commands and report excerpt in this capture are a recorded replay.

![Recorded retry-lab reset and offline reports, showing verified completed evidence and exit code 2 for the partial bundle](../../../assets/ui/walkthroughs/reset-recovery.png)

## Completion and cleanup

**Effect:** The clean-checkout run yielded two verified comparisons, and the standalone reader classified the actual partial bundle as incomplete with exit code 2. [Qualification result](../../../evidence/qualification/clean-checkout.json)

**Cleanup:** Check the exact project and listed resources before removing its two containers, single network, and two volumes. The checkpoint-loss fixture cleans up its separate project. Keep the exports with their original evidence indices. [Scoped reset instructions](../../demo-runbook.md#capture-the-incomplete-run-and-reset)

## Known gaps and evidence

**Recovery:** Preserve a partial export and check the last documented phase. Use a fresh output path when retrying. If reset refuses ownership, return to the original checkout and local Docker context. [Diagnostic steps](../../demo-runbook.md#diagnose-startup-run-or-cleanup-failures)

The clean-checkout run was exercised on local macOS ARM64. Human Support/Admin review of the recovery instructions remains pending. [Persona coverage](../../internal/persona-story-test-index.md)

## References

- [Specification and A10](../../../specs/001-retry-recovery-lab/spec.md)
- [Complete inventory replay](../../../evidence/inventory/report.md)
- [Complete scheduling replay](../../../evidence/scheduling/report.md)
- [Partial comparison and report](../../../evidence/qualification/incomplete/report.md)
- [Evidence contract](../../../specs/001-retry-recovery-lab/contracts/message-evidence.md)

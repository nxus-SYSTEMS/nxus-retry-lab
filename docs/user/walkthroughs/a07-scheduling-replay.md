# A07 Scheduling replay after a committed booking

Compare application results after the same appointment delivery is recovered in naïve and protected mode.

## Arrange the workspace

Run commands from the repository root in the locked CPython 3.11 environment. For a live run, provision the pinned local images and select the local Docker context as shown in the [demo runbook](../../demo-runbook.md#prepare-the-worktree-and-local-images). You can inspect the retained record without Docker.

## Launch the lab

For the live comparison, create a fresh project and output parent in the same shell. Wait for `ready` before continuing.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
REVIEW_OUT=$(mktemp -d /tmp/nxus-retry-review.XXXXXXXX)
LAB_PROJECT=$(uv run --locked python -c 'from uuid import uuid4; print("review-" + uuid4().hex)')
uv run --locked retry-lab start --project "$LAB_PROJECT"
```

## Synthetic sample data

1. Start with an empty scheduling store. Event `booking-event` represents operation `booking-intent`.
2. Book `patient-1`, `provider-1`, `room-1` and `equipment-1` at `location-1` for the 30-minute slot starting `2030-01-15T14:00:00Z`.

## Run the case

Run the live scheduling comparison and read both recovery results.

```sh
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario scheduling \
  --output "$REVIEW_OUT/scheduling"
uv run --locked retry-lab report --input "$REVIEW_OUT/scheduling"
for mode in naive protected; do
  printf '%s\n' "$mode"
  sed -n '7p;9p;12p;14p;16p' "$REVIEW_OUT/scheduling/$mode.jsonl"
done
```

For recorded inspection, follow the [naïve trace](../../../evidence/scheduling/naive.jsonl) and [protected trace](../../../evidence/scheduling/protected.jsonl). In each file, match the committed appointment and its allocation rows at 9 and 16. Compare original result row 7 with recovery result row 14 after the broker-marked redelivery at 12.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own trace or case record for its observations.

## Completion and cleanup

**Effect:** Both retained legs kept the original appointment and the same four allocations. The naïve recovery returned `resource_conflict`. The protected recovery returned the original `appointment_id`.

**Cleanup:** Reset only the project you started, using its exact name. Keep the export for offline review.

```sh
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

## Known gaps and evidence

**Recovery:** Preserve the bundle if a result, checkpoint or independent snapshot is missing. Inspect the trace before starting again. A positive publish confirmation alone leaves the booking outcome unknown.

The recorded execution used revision `42ac32f31dd16eca922a5083f90c039b86df95b8`. [Scheduling comparison index](../../../evidence/scheduling/comparison.json) · [Readback summary](../../../evidence/scheduling/report.md)

## References

- [ST-03 and A07 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-3--distinguish-booking-replay-from-resource-contention-p2)
- [Scheduling fixture](../../../scenarios/scheduling.json) · [Live scheduling test](../../../tests/acceptance/test_rabbitmq_scheduling.py)

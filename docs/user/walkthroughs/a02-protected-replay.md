# A02 Protected inventory replay

Check that the replacement worker recovers the original reservation result after a real commit and crash.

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

1. Seed 10 units of item `stock` in the protected run.
2. Publish `event-1` for `intent-1` with quantity one. The test keeps those identities on redelivery.

## Run the case

Run a live comparison and read the protected application results alongside the database snapshots.

```sh
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario inventory \
  --output "$REVIEW_OUT/inventory"
uv run --locked retry-lab report --input "$REVIEW_OUT/inventory"
sed -n '7p;9p;12p;14p;16p' "$REVIEW_OUT/inventory/protected.jsonl"
```

For recorded inspection, open the [retained protected trace](../../../evidence/inventory/protected.jsonl). Check that row 12 is a broker-marked redelivery and that row 14 reports `replayed`. Match its `reservation_id` to the original result at row 7 and the independently read reservation at rows 9 and 16.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own trace or case record for its observations.

## Completion and cleanup

**Effect:** The retained run kept stock at 9 across recovery and had one receipt, one result and one reservation. The replay returned the original reservation ID.

**Cleanup:** Reset only the project you started, using its exact name. Keep the export for offline review.

```sh
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

## Known gaps and evidence

**Recovery:** If result IDs differ or a required readback is missing, capture the run status and preserve the export. Use the report to locate the last observed phase before attempting a fresh comparison.

The recorded execution used revision `475ad6765cebfe0b34fc11038c0c02c443143c84`. [Protected manifest](../../../evidence/inventory/protected.manifest.json) · [Comparison index](../../../evidence/inventory/comparison.json)

## References

- [ST-01 and A02 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-1--reproduce-a-committed-change-before-acknowledgment-p1)
- [Inventory fixture](../../../scenarios/inventory.json) · [Protected transaction and independent readback](../../../src/retry_lab/store.py)

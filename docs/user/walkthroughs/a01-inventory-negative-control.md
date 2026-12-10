# A01 Inventory negative control

Follow a single confirmed publish through a crash after commit and look for a duplicate reservation in the naïve leg.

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

1. The inventory fixture seeds item `stock` with 10 units.
2. Event `event-1` carries operation `intent-1` and requests one unit. Both modes receive the same fixture in separate run namespaces.

## Run the case

Run the live comparison and inspect its naïve trace.

```sh
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario inventory \
  --output "$REVIEW_OUT/inventory"
uv run --locked retry-lab report --input "$REVIEW_OUT/inventory"
sed -n '5p;8,10p;12p;16p' "$REVIEW_OUT/inventory/naive.jsonl"
```

For recorded inspection, run `uv run --locked --offline retry-lab report --input evidence/inventory` and use the [retained naïve trace](../../../evidence/inventory/naive.jsonl). Compare delivery rows 5 and 12 for the same event, operation and body digest. Row 12 is broker-marked as a redelivery. The checkpoint and forced exit at rows 8 and 10 bound the crash. Independent readback at rows 9 and 16 shows the stock change.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own trace or case record for its observations.

## Completion and cleanup

**Effect:** The retained run had stock 9 and one reservation at the checkpoint. After recovery it had stock 8 and two distinct reservations for the same operation. The trace recorded one confirmed publish.

**Cleanup:** Reset only the project you started, using its exact name. Keep the export for offline review.

```sh
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

## Known gaps and evidence

**Recovery:** Keep a partial bundle if the checkpoint, worker exit or redelivery is missing. Inspect the last observed phase and reconcile any ambiguous commit before starting a fresh run. A client acknowledgment attempt leaves broker settlement unknown.

The recorded execution used revision `475ad6765cebfe0b34fc11038c0c02c443143c84`. [Naïve manifest](../../../evidence/inventory/naive.manifest.json) · [Comparison index](../../../evidence/inventory/comparison.json)

## References

- [ST-01 and A01 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-1--reproduce-a-committed-change-before-acknowledgment-p1)
- [Inventory fixture](../../../scenarios/inventory.json) · [Live comparison test](../../../tests/acceptance/test_rabbitmq_inventory.py)

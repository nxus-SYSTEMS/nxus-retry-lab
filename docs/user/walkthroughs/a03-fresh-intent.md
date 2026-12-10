# A03 Apply a fresh intent after recovery

After a protected reservation has recovered, send the same business input under two fresh identifiers and check that it can reserve another unit.

## Arrange the workspace

Run commands from the repository root using locked CPython 3.11. For a fresh live run, prepare the pinned images and local Docker context in the [demo runbook](../../demo-runbook.md#prepare-the-worktree-and-local-images). Recorded inspection needs only the retained JSON file.

## Launch the lab

For a live run, put uv in offline mode after setup. Pytest starts a fresh test-owned RabbitMQ and PostgreSQL project and waits for readiness.

## Synthetic sample data

1. Seed 10 units of item `stock`. The original one-unit request uses `event-1` and `intent-1`.
2. After crash recovery, publish a one-unit request for the same item as `fresh-event` and `fresh-intent`.

## Run the case

Run the live test that recovers the original request and then sends the distinct intent in the same protected run.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
CASE_OUT=$(mktemp -d /tmp/retry-a03.XXXXXXXX)
RETRY_LAB_IDENTITY_DIR="$CASE_OUT" \
  uv run --locked pytest -q tests/acceptance/test_rabbitmq_inventory.py -k test_a03_new_intent_after_protected_crash_recovery
```

Compare `before` and `after` in the fresh `a03.json`. For recorded inspection, use `cases.a03` in the [retained identity results](../../../evidence/inventory/identity-verification.json). Check that the two reservation IDs differ and each row links to its own operation ID.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own JSON keys for the observations below.

## Completion and cleanup

**Effect:** The recorded recovery left 9 units. The fresh request reduced stock to 8 and the second reservation had a new ID.

**Cleanup:** The test fixture resets its own exact project during teardown. Keep the separate `CASE_OUT` directory to inspect the fresh case record.

## Known gaps and evidence

**Recovery:** If the initial protected recovery is incomplete, preserve its status before retrying. The recorded A03 excerpt contains before and after database reads. The A02 comparison shows the checkpoint and redelivery chain separately.

The recorded case used revision `8017e3efe65d74c8850d0d70be5aabfc6773d1b0`. [Recorded A02 comparison](../../../evidence/inventory/comparison.json)

## References

- [ST-02 and A03 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-2--distinguish-replay-changed-input-and-new-intent-p1)
- [Inventory fixture](../../../scenarios/inventory.json) · [A03 live test](../../../tests/acceptance/test_rabbitmq_inventory.py)

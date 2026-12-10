# A06 Race two events for one operation

Watch two workers reach the pre-transaction gate and check whether competing for one operation produces one durable result.

## Arrange the workspace

Run commands from the repository root using locked CPython 3.11. For a fresh live run, prepare the pinned images and local Docker context in the [demo runbook](../../demo-runbook.md#prepare-the-worktree-and-local-images). Recorded inspection needs only the retained JSON file.

## Launch the lab

For a live run, put uv in offline mode after setup. Pytest starts a fresh test-owned RabbitMQ and PostgreSQL project and waits for readiness.

## Synthetic sample data

1. Seed item `stock` with 10 units.
2. Publish `event-first` and `event-second`, each requesting one unit under the same operation `one-intent`.

## Run the case

Run the live synchronized race with two isolated workers.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
CASE_OUT=$(mktemp -d /tmp/retry-a06.XXXXXXXX)
RETRY_LAB_IDENTITY_DIR="$CASE_OUT" \
  uv run --locked pytest -q tests/acceptance/test_rabbitmq_inventory.py -k test_a06_two_workers_race_on_one_operation
```

Open `a06.json` and compare `arrival_gate`, `outcomes` and `state`. For recorded inspection, open `cases.a06` in the [retained identity results](../../../evidence/inventory/identity-verification.json). Verify distinct worker and event IDs at the gate, then match both outcome IDs to the committed reservation and check that both receipts point to `one-intent`.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own JSON keys for the observations below.

## Completion and cleanup

**Effect:** The retained case observed one `applied` and one `replayed` disposition with the same application result. Committed stock was 9 with one reservation and result and two receipts.

**Cleanup:** The test fixture resets its own exact project during teardown. Keep the separate `CASE_OUT` directory to inspect the fresh case record.

## Known gaps and evidence

**Recovery:** If either worker never reaches the gate or a result is missing, keep the output and inspect the recorded sessions before retrying. Either worker may win on a new run.

The recorded case used revision `8017e3efe65d74c8850d0d70be5aabfc6773d1b0`.

## References

- [ST-02 and A06 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-2--distinguish-replay-changed-input-and-new-intent-p1)
- [A06 live test](../../../tests/acceptance/test_rabbitmq_inventory.py) · [Receipt and operation claims](../../../src/retry_lab/store.py)

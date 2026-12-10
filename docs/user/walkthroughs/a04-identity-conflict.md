# A04 Reject reused identity with changed input

Exercise event reuse and operation reuse in separate runs, then let the same worker accept a valid follow-up in each run.

## Arrange the workspace

Run commands from the repository root using locked CPython 3.11. For a fresh live run, prepare the pinned images and local Docker context in the [demo runbook](../../demo-runbook.md#prepare-the-worktree-and-local-images). Recorded inspection needs only the retained JSON file.

## Launch the lab

For a live run, put uv in offline mode after setup. Pytest starts a fresh test-owned RabbitMQ and PostgreSQL project and waits for readiness.

## Synthetic sample data

1. Each run begins with 10 units of `stock` and a committed one-unit reservation under `event-1` and `intent-1`.
2. The event case requests two units using `event-1` with `fresh-intent`. The operation case requests two units using `fresh-event` with `intent-1`.
3. Each run follows the rejection with one unit from a new event and operation, both named `valid-follow-up`.

## Run the case

Run both live variants.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
CASE_OUT=$(mktemp -d /tmp/retry-a04.XXXXXXXX)
RETRY_LAB_IDENTITY_DIR="$CASE_OUT" \
  uv run --locked pytest -q tests/acceptance/test_rabbitmq_inventory.py -k test_a04_conflict_is_terminal_and_worker_accepts_followup
```

Open `a04-event.json` and `a04-operation.json`. For recorded inspection, use `cases.a04-event` and `cases.a04-operation` in the [retained identity results](../../../evidence/inventory/identity-verification.json). Match `rejected.result.kind` to the key the test reused. Match `diagnostic_id` to the durable conflict row in `after_conflict`, then compare `after_conflict` with `after_followup`.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own JSON keys for the observations below.

## Completion and cleanup

**Effect:** Each recorded conflict left stock at 9 with the original receipt, result and reservation. Each valid follow-up reduced stock to 8. The live test observes a client terminal reject attempt and checks that the next delivery is the valid follow-up.

**Cleanup:** The test fixture resets its own exact project during teardown. Keep the separate `CASE_OUT` directory to inspect the fresh case record.

## Known gaps and evidence

**Recovery:** Use the diagnostic ID and the conflict kind when reviewing an unexpected reuse. Reconcile the original result before any new attempt. The retained result gives the diagnostic and delivery disposition. The live worker test checks continuation and leaves broker settlement confirmation unknown.

The recorded cases used revision `8017e3efe65d74c8850d0d70be5aabfc6773d1b0`.

## References

- [ST-02 and A04 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-2--distinguish-replay-changed-input-and-new-intent-p1)
- [A04 live tests](../../../tests/acceptance/test_rabbitmq_inventory.py) · [Delivery transactions and diagnostics](../../../src/retry_lab/store.py)

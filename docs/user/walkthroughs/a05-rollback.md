# A05 Verify rollback before worker restart

Stop a worker after its writes are staged but before commit. Read the store independently after confirmed exit and before starting a replacement.

## Arrange the workspace

Run commands from the repository root using locked CPython 3.11. For a fresh live run, prepare the pinned images and local Docker context in the [demo runbook](../../demo-runbook.md#prepare-the-worktree-and-local-images). Recorded inspection needs only the retained JSON file.

## Launch the lab

For a live run, put uv in offline mode after setup. Pytest starts a fresh test-owned RabbitMQ and PostgreSQL project and waits for readiness.

## Synthetic sample data

1. Start with 10 units of item `stock`.
2. Use the protected fixture's one-unit request with `event-1` and `intent-1`. The test selects the `precommit` checkpoint.

## Run the case

Run the live rollback test. The harness controls the worker stop, the independent read and the restart.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
CASE_OUT=$(mktemp -d /tmp/retry-a05.XXXXXXXX)
RETRY_LAB_IDENTITY_DIR="$CASE_OUT" \
  uv run --locked pytest -q tests/acceptance/test_rabbitmq_inventory.py -k test_a05_rollback_is_seen_after_exit_before_restart
```

Inspect `observations` in `a05.json`. For recorded inspection, open `cases.a05.observations` in the [retained identity results](../../../evidence/inventory/identity-verification.json). Row 6 names `precommit` and `writes_staged`. Row 7 confirms the forced exit. Read row 8 before the next worker becomes ready at row 9. Check the broker flag and body digest at row 10 against the original delivery at row 5. Compare independent readback at rows 8 and 14.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own JSON keys for the observations below.

## Completion and cleanup

**Effect:** After exit and before restart, the retained read showed stock 10 and no receipt, result or reservation. After broker redelivery it showed stock 9 and one of each. The trace recorded one publish attempt.

**Cleanup:** The test fixture resets its own exact project during teardown. Keep the separate `CASE_OUT` directory to inspect the fresh case record.

## Known gaps and evidence

**Recovery:** If the staged-write checkpoint, exit or independent pre-restart read is missing, preserve the incomplete trace. Use the actual database state and reconcile the delivery before starting a fresh run.

The recorded case used revision `8017e3efe65d74c8850d0d70be5aabfc6773d1b0`.

## References

- [ST-02 and A05 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-2--distinguish-replay-changed-input-and-new-intent-p1)
- [A05 live test](../../../tests/acceptance/test_rabbitmq_inventory.py) · [Worker checkpoint and restart](../../../src/retry_lab/runner.py)

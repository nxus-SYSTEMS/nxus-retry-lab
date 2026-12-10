# A09 Reject a changed slot under the original operation ID

Change the slot while keeping the protected operation ID and check that the result is classified as an identity conflict.

## Arrange the workspace

Run commands from the repository root using locked CPython 3.11. For a fresh live run, prepare the pinned images and local Docker context in the [demo runbook](../../demo-runbook.md#prepare-the-worktree-and-local-images). Recorded inspection needs only the retained JSON file.

## Launch the lab

For a live run, put uv in offline mode after setup. Pytest starts a fresh test-owned RabbitMQ and PostgreSQL project and waits for readiness.

## Synthetic sample data

1. Commit a booking using `event-original` and operation `intent`, with the fixture resources and the slot starting `2030-01-15T14:00:00Z`.
2. Send `event-changed` with the same operation ID and resources, moving the start to the available `2030-01-15T14:30:00Z` slot.

## Run the case

Run the live changed-slot case and inspect its rejection and independent before and after readbacks.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
CASE_OUT=$(mktemp -d /tmp/retry-a09.XXXXXXXX)
RETRY_LAB_IDENTITY_DIR="$CASE_OUT" \
  uv run --locked pytest -q tests/acceptance/test_rabbitmq_scheduling.py -k test_a09_reused_intent_for_available_slot_is_terminal
```

Open `a09.json`. For recorded inspection, use `cases.a09` in the [retained capacity results](../../../evidence/scheduling/capacity-verification.json). Match `conflict.result.diagnostic_id` to `after.conflicts`. Verify `before` and `after` retain the same appointment, allocations, receipt and operation result.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own JSON keys for the observations below.

## Completion and cleanup

**Effect:** The recorded second delivery returned `identity_conflict` with kind `operation`. Every committed allocation still belonged to the original slot and the original appointment remained intact.

**Cleanup:** The test fixture resets its own exact project during teardown. Keep the separate `CASE_OUT` directory to inspect the fresh case record.

## Known gaps and evidence

**Recovery:** Reconcile the original appointment using its durable result and the conflict diagnostic. Check the confirmed slot before submitting a separate booking intent. The A08 adjacent case demonstrates the slot boundary separately.

The recorded case used revision `42ac32f31dd16eca922a5083f90c039b86df95b8`. [A08 resource contention](a08-resource-contention.md)

## References

- [ST-03 and A09 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-3--distinguish-booking-replay-from-resource-contention-p2)
- [Scheduling fixture](../../../scenarios/scheduling.json) · [A09 live test](../../../tests/acceptance/test_rabbitmq_scheduling.py)

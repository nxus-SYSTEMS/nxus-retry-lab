# A08 Race distinct bookings for shared capacity

Run separate contention cases to verify that a losing booking leaves no appointment or allocation, then check the adjacent slot boundary.

## Arrange the workspace

Run commands from the repository root using locked CPython 3.11. For a fresh live run, prepare the pinned images and local Docker context in the [demo runbook](../../demo-runbook.md#prepare-the-worktree-and-local-images). Recorded inspection needs only the retained JSON file.

## Launch the lab

For a live run, put uv in offline mode after setup. Pytest starts a fresh test-owned RabbitMQ and PostgreSQL project and waits for readiness.

## Synthetic sample data

1. The original booking starts at `2030-01-15T14:00:00Z` with `patient-1`, `provider-1`, `room-1` and `equipment-1` at `location-1`.
2. The tests publish `event-1` and `event-2` for two distinct booking operations. Same-slot pairs share one of the patient, provider, room or equipment IDs per case. The cross-location case shares the provider with a booking at `location-2`.
3. The adjacent case keeps the original resources and moves the second start to `2030-01-15T14:30:00Z`.

## Run the case

Run the matrix in both modes. The harness waits for the two workers at the gate before releasing them.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
CASE_OUT=$(mktemp -d /tmp/retry-a08.XXXXXXXX)
RETRY_LAB_IDENTITY_DIR="$CASE_OUT" \
  uv run --locked pytest -q tests/acceptance/test_rabbitmq_scheduling.py -k test_a08_distinct_bookings_respect_capacity
```

Inspect the `a08-*.json` files. For recorded inspection, start with `cases.a08-protected-cross_location` and `cases.a08-protected-adjacent` in the [retained capacity results](../../../evidence/scheduling/capacity-verification.json). Compare `outcomes` with `state.appointments` and `state.allocations`. Repeat for the other mode and resource cases.

![Recorded inventory and scheduling reports showing verified status and readback rows 9 and 16](../../../assets/ui/walkthroughs/record-inspection.png)

The image shows excerpts from the retained comparison reports. Use the case's own JSON keys for the observations below.

## Completion and cleanup

**Effect:** Each recorded same-slot pair produced one success and one `resource_conflict`, with four allocations belonging to the winning appointment. Each adjacent pair produced two appointments with four allocations each.

**Cleanup:** The test fixture resets its own exact project during teardown. Keep the separate `CASE_OUT` directory to inspect the fresh case record.

## Known gaps and evidence

**Recovery:** If two same-slot requests both succeed for the shared resource, or a losing booking leaves an allocation, keep the case and stop interpreting it as verified. The harness proves these synthetic capacity cases under the observed local runs. Fresh runs can choose a different winning worker.

The recorded cases used revision `42ac32f31dd16eca922a5083f90c039b86df95b8`.

## References

- [ST-03 and A08 acceptance](../../../specs/001-retry-recovery-lab/spec.md#user-story-3--distinguish-booking-replay-from-resource-contention-p2)
- [Scheduling fixture](../../../scenarios/scheduling.json) · [A08 live matrix](../../../tests/acceptance/test_rabbitmq_scheduling.py)

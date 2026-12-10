# Retry lab comparison

Scenario: scheduling
Run status: verified

Expected from fixture: one appointment and four allocations in each mode. The naive replay reports resource_conflict. The protected replay returns the original appointment.

## naive

Status: verified

[Trace](naive.jsonl) · [Manifest](naive.manifest.json)
- Independent at_checkpoint readback (observation 9): 1 appointments, 4 allocations.
- Independent after_recovery readback (observation 16): 1 appointments, 4 allocations.

## protected

Status: verified

[Trace](protected.jsonl) · [Manifest](protected.manifest.json)
- Independent at_checkpoint readback (observation 9): 1 appointments, 4 allocations.
- Independent after_recovery readback (observation 16): 1 appointments, 4 allocations.


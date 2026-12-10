# Retry lab comparison

Scenario: inventory
Run status: verified

Expected from fixture: stock 8 and two naïve reservations, stock 9 and one protected reservation with the original ID.

## naive

Status: verified

[Trace](naive.jsonl) · [Manifest](naive.manifest.json)
- Independent at_checkpoint readback (observation 9): stock 9, 1 reservations.
- Independent after_recovery readback (observation 16): stock 8, 2 reservations.

## protected

Status: verified

[Trace](protected.jsonl) · [Manifest](protected.manifest.json)
- Independent at_checkpoint readback (observation 9): stock 9, 1 reservations.
- Independent after_recovery readback (observation 16): stock 9, 1 reservations.


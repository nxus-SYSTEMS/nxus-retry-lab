# AC-06 · Review a real incomplete JetStream trial

For reviewers and operators diagnosing incomplete proof. A real JetStream worker and PostgreSQL store produced comparison `40ca56a7fd124aa2b095569711d9333f` at clean revision `087694e380544bde45a803f9e8055bc105ba52ff`. The test withheld the supervisor's checkpoint observation. [Specification](../../../specs/002-compare-broker-recovery/spec.md) · [Qualification](../../../evidence/broker-comparison/qualification.json)

## Arrange the workspace

**Step 0.** To reproduce the live test, prepare a reviewed CPython 3.11 checkout with the comparison extra and the pinned local images. Reserve a fresh output parent outside the checkout. For recorded replay, use the retained bundle with the baseline install. [Quickstart](../../../specs/002-compare-broker-recovery/quickstart.md)

## Launch the lab

**Step 1.** From the checkout root, install the comparison dependencies and choose an unused output path. The acceptance test manages its own named project and cleans it up.

```sh
uv sync --locked --extra broker-comparison --python 3.11 --no-python-downloads
LAB_EXPORT=$(mktemp -d /tmp/retry-brokers-checkpoint.XXXXXXXX)
```

## Synthetic sample data

1. The protected JetStream trial uses stock 10 and a one-unit request for the invented inventory item. [Inventory fixture](../../../scenarios/inventory.json)
2. Only JetStream protected starts. The other three slots are recorded as unstarted. The retained trial run ID is `f2da1c7c820b45e7a5a05adf5e5abd93`. [Partial comparison index](../../../evidence/broker-comparison/incomplete/comparison.json)

## Run the case

**Step 2.** Capture the incomplete live run, then review it offline. The test itself exits `0` when the missing proof is classified correctly. The report takes exit `2`.

```sh
(
  set -e
  RETRY_LAB_COMPARISON_EVIDENCE_DIR="$LAB_EXPORT/incomplete" \
    .venv/bin/python -m pytest -q tests/acceptance/test_broker_comparison.py \
    -k test_missing_jetstream_checkpoint
  replay_rc=0
  .venv/bin/retry-lab report --input "$LAB_EXPORT/incomplete" || replay_rc=$?
  test "$replay_rc" -eq 2
)
```

To inspect the retained execution, pass `evidence/broker-comparison/incomplete` to the same report command. The raw trace contains the accepted publish, first delivery, worker-reported commit and confirmed worker exit. Its only independent readback is the initial stock 10. The report names the missing checkpoint and leaves the final committed effect unknown. [Live trace](../../../evidence/broker-comparison/incomplete/trials/jetstream/protected.jsonl) · [Recorded report](../../../evidence/broker-comparison/incomplete/report.md)

![Rendered terminal excerpt showing the protected JetStream slot incomplete at the missing checkpoint, three unstarted slots, and exit 2](../../../assets/ui/walkthroughs/broker-comparison/ac-06.png)

## Completion and cleanup

**Effect:** The real harness preserved a partial trace and the offline reader returned `2`. The trace records the observations that occurred before the missing proof. [Executed checks](../../../evidence/broker-comparison/qualification.json)

**Cleanup:** The acceptance fixture resets its owned project and checks the exported bytes survived. Keep the partial bundle for review. [Acceptance test](../../../tests/acceptance/test_broker_comparison.py)

## Known gaps and evidence

**Recovery:** Keep the partial export. Check the named checkpoint and the worker-exit observation before attempting another run. Use a fresh project and output path for a new four-trial comparison. The final committed effect of this incomplete trial remains unknown. [Evidence contract](../../../specs/002-compare-broker-recovery/contracts/comparison-evidence.md)

The test intentionally withholds the checkpoint observation. It exercises a missing-proof condition on the local qualified host. Human Support/Admin validation remains pending. [Persona trace index](../../internal/persona-story-test-index.md)

## References

- [AC-06 and comparison acceptance](../../../specs/002-compare-broker-recovery/spec.md)
- [Partial JetStream manifest](../../../evidence/broker-comparison/incomplete/trials/jetstream/protected.manifest.json)
- [Qualification record](../../../evidence/broker-comparison/qualification.json)

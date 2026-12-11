# AC-04 Read the four-slot comparison report

Compare the business results by protection mode and trace each result to the broker’s own delivery and acknowledgment evidence.

## Arrange the workspace

Run from the repository root with CPython 3.11 and the locked environment. For a live run, install the `broker-comparison` extra, select a local Docker context and provision the three pinned images. A retained replay needs the CLI and the evidence directory. [Checkout and image setup](../../../specs/002-compare-broker-recovery/quickstart.md#prepare-a-reviewed-local-checkout) · [Pinned Compose images](../../../compose.yaml)

## Launch the lab

For a live run, create a fresh project name and an output parent outside the checkout. Continue when the three-service profile reports `ready`. For recorded review, proceed to the retained evidence in [Run the case](#run-the-case).

```sh
LAB_PROJECT="retry-brokers-$(.venv/bin/python -c 'from uuid import uuid4; print(uuid4().hex[:12])')"
LAB_EXPORT=$(mktemp -d /tmp/retry-brokers.XXXXXXXX)
.venv/bin/retry-lab start --project "$LAB_PROJECT" --profile broker-comparison
```

## Synthetic sample data

1. Use the same 10-unit `stock` seed and one-unit `event-1`/`intent-1` reservation request in four isolated trials.
2. Compare RabbitMQ and JetStream naïve slots. Their retained runs finish with stock 8 and two distinct reservations each.
3. Compare RabbitMQ and JetStream protected slots. Their retained runs finish with stock 9 and preserve their own original reservation ID. [Inventory fixture](../../../scenarios/inventory.json)

## Run the case

A fresh comparison always runs four slots. To record one, use the owned project and a new `inventory` child under the output parent.

```sh
.venv/bin/retry-lab compare-brokers --project "$LAB_PROJECT" --output "$LAB_EXPORT/inventory"
```

Run the offline reader against the retained bundle. To replay your own export, replace the input with `"$LAB_EXPORT/inventory"`.

```sh
.venv/bin/retry-lab report --input evidence/broker-comparison/complete
```

Look for `recorded_replay`, `verified` and all four slots. Open each trace through the saved report or index. Check publication at 3–4, delivery at 6 and 13, checkpoint at 9, forced exit at 11, independent reads at 2, 10 and 18, and replacement acknowledgment attempt at 16. Observation 17 reports RabbitMQ receipt as unknown and JetStream receipt as confirmed in these runs. Compare reservation counts and IDs within each slot. [Saved report](../../../evidence/broker-comparison/complete/report.md) · [Comparison index and digest-linked traces](../../../evidence/broker-comparison/complete/comparison.json)

![Recorded replay of the verified four-slot matrix with initial, checkpoint and final inventory evidence](../../../assets/ui/walkthroughs/broker-comparison/ac-04.png)

## Completion and cleanup

**Effect:** The retained comparison `3399582e63484d5387ffb558a92f439e` verified both modes on both brokers. Each slot supplies independently attributed evidence for its own outcome. The replay exits 0 for the complete bundle.

**Cleanup:** After a live run, reset the exact project you launched and keep its export for review. Recorded review uses the retained bundle and starts no services.

```sh
.venv/bin/retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

## Known gaps and evidence

**Recovery:** Keep both the export and its status. Exit 2 identifies incomplete evidence. Exit 1 identifies a fully observed contradiction in a matched comparison. Inspect the affected slot and phase before a fresh run. [Evidence and verdict rules](../../../specs/002-compare-broker-recovery/contracts/comparison-evidence.md#verdict-and-offline-integrity)

The qualification measured first useful `compare-brokers` progress at 131.3 ms. The recorded JetStream redelivery waits reflect its acknowledgment timer. Cross-broker scheduling is planned for a later increment. The recorded comparison ran from clean revision `087694e380544bde45a803f9e8055bc105ba52ff` on macOS ARM64 with CPython 3.11.13. [Qualification and artifact hashes](../../../evidence/broker-comparison/qualification.json)

## References

- [US2 and AC-04](../../../specs/002-compare-broker-recovery/spec.md#user-story-2--show-the-duplicate-effect-in-the-control-p2) · [Live and offline verifier](../../../src/retry_lab/report.py) · [Four-slot CLI acceptance test](../../../tests/acceptance/test_broker_comparison.py)
- [Requirements and readiness checklist](../../../specs/002-compare-broker-recovery/checklists/requirements.md) · [Broker evidence contract](../../../specs/002-compare-broker-recovery/contracts/comparison-evidence.md)

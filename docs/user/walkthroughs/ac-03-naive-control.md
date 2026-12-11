# AC-03 Observe the duplicate effect in the naïve control

Follow the redelivery in each naïve slot and verify that the original reservation remains alongside a distinct second reservation.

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

1. Start each naïve trial with 10 units of item `stock` and zero reservations.
2. Use one request, `event-1` for `intent-1`, for one unit of `stock`.
3. Select the two naïve slots in the report. Each uses the same `postcommit-preack` checkpoint as its protected counterpart. [Inventory fixture](../../../scenarios/inventory.json)

## Run the case

A fresh comparison always runs four slots. To record one, use the owned project and a new `inventory` child under the output parent.

```sh
.venv/bin/retry-lab compare-brokers --project "$LAB_PROJECT" --output "$LAB_EXPORT/inventory"
```

Inspect both naïve traces. For a fresh run, select `"$LAB_EXPORT/inventory"` as `EVIDENCE_DIR`.

```sh
EVIDENCE_DIR=evidence/broker-comparison/complete
for broker in rabbitmq jetstream; do
  printf '%s\n' "$broker"
  sed -n '2,4p;6p;9,11p;13p;15p;18p' "$EVIDENCE_DIR/trials/$broker/naive.jsonl"
done
```

Check the one publish attempt and its acceptance at observations 3–4. Match the first and replacement deliveries at 6 and 13, after the checkpoint at 9 and forced exit at 11. Compare the checkpoint reservation at 10 with both final records at 18. Both records should carry `intent-1` and quantity one, with two distinct reservation IDs including the original. [RabbitMQ naïve trace](../../../evidence/broker-comparison/complete/trials/rabbitmq/naive.jsonl) · [JetStream naïve trace](../../../evidence/broker-comparison/complete/trials/jetstream/naive.jsonl)

![Recorded naïve readbacks showing stock 9 with one reservation then stock 8 with the original and a new reservation](../../../assets/ui/walkthroughs/broker-comparison/ac-03.png)

## Completion and cleanup

**Effect:** In both retained naïve trials, stock went from 10 before publish to 9 at the checkpoint and 8 after recovery. Both replacement deliveries created a second reservation for the same one-unit intent.

**Cleanup:** After a live run, reset the exact project you launched and keep its export for review. Recorded review uses the retained bundle and starts no services.

```sh
.venv/bin/retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

## Known gaps and evidence

**Recovery:** Keep the trace when the broker redelivery, checkpoint or original reservation cannot be established. If valid independent observations show an unexpected quantity or row count, inspect the reported contradiction before another run. [Recovery instructions](../recovery.md)

The retained naïve run IDs are `5ed00d335ddd4f8c93c03a798219137d` for RabbitMQ and `93658d1c466d46daad596dc9bed89552` for JetStream. The recorded comparison ran from clean revision `087694e380544bde45a803f9e8055bc105ba52ff` on macOS ARM64 with CPython 3.11.13. [Qualification and artifact hashes](../../../evidence/broker-comparison/qualification.json)

## References

- [US2 and AC-03](../../../specs/002-compare-broker-recovery/spec.md#user-story-2--show-the-duplicate-effect-in-the-control-p2) · [Inventory mutation and independent readback](../../../src/retry_lab/store.py)
- [Requirements and readiness checklist](../../../specs/002-compare-broker-recovery/checklists/requirements.md) · [Broker evidence contract](../../../specs/002-compare-broker-recovery/contracts/comparison-evidence.md)

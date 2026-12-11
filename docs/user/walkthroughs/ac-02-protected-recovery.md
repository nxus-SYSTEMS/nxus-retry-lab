# AC-02 Recover the original protected reservation

Check the replacement’s delivery and returned reservation ID against the original records in each protected trial.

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

1. Seed 10 units of item `stock` with zero reservations for each protected trial.
2. Publish the one-unit `event-1` request for `intent-1`. The replay keeps those identities and the same request body inside its own trial.
3. Match the original and recovered reservation IDs within each protected slot. [Inventory fixture](../../../scenarios/inventory.json)

## Run the case

A fresh comparison always runs four slots. To record one, use the owned project and a new `inventory` child under the output parent.

```sh
.venv/bin/retry-lab compare-brokers --project "$LAB_PROJECT" --output "$LAB_EXPORT/inventory"
```

Inspect the protected records below. For a fresh run, change `EVIDENCE_DIR` to `"$LAB_EXPORT/inventory"`.

```sh
EVIDENCE_DIR=evidence/broker-comparison/complete
for broker in rabbitmq jetstream; do
  printf '%s\n' "$broker"
  sed -n '3,4p;6p;8p;10,11p;13p;15,18p' "$EVIDENCE_DIR/trials/$broker/protected.jsonl"
done
```

Observations 3–4 in each retained trace record one publication attempt and acceptance. Match the event ID, operation ID and body digest at deliveries 6 and 13, with the original worker exit at 11. For RabbitMQ, the replacement delivery has `redelivered: true`. For JetStream, both deliveries have the same stream and consumer and the same stream sequence as the PubAck, with delivery count rising from 1 to 2. Compare results 8 and 15 and independent reads 10 and 18. [RabbitMQ protected trace](../../../evidence/broker-comparison/complete/trials/rabbitmq/protected.jsonl) · [JetStream protected trace](../../../evidence/broker-comparison/complete/trials/jetstream/protected.jsonl)

![Recorded protected recovery showing native redelivery evidence and the original reservation ID for each broker](../../../assets/ui/walkthroughs/broker-comparison/ac-02.png)

## Completion and cleanup

**Effect:** Both replays returned their own original reservation ID and left stock 9 with one one-unit reservation. Each replacement attempted acknowledgment. The retained RabbitMQ receipt is unknown and JetStream recorded confirmation.

**Cleanup:** After a live run, reset the exact project you launched and keep its export for review. Recorded review uses the retained bundle and starts no services.

```sh
.venv/bin/retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

## Known gaps and evidence

**Recovery:** If a delivery identity or reservation ID cannot be matched, keep the original output and use the offline report to locate the missing or contradictory proof. Reconcile the existing run before retrying. [Recovery instructions](../recovery.md)

The retained protected run IDs are `72e5a4a081be49f9bf6be602ed6445f4` for RabbitMQ and `60cbf20270b94603a5c2db37076eaaf9` for JetStream. The recorded comparison ran from clean revision `087694e380544bde45a803f9e8055bc105ba52ff` on macOS ARM64 with CPython 3.11.13. [Qualification and artifact hashes](../../../evidence/broker-comparison/qualification.json)

## References

- [US1 and AC-02](../../../specs/002-compare-broker-recovery/spec.md#user-story-1--verify-protected-recovery-across-both-brokers-p1) · [RabbitMQ adapter](../../../src/retry_lab/transports/rabbitmq.py) · [JetStream adapter](../../../src/retry_lab/transports/jetstream.py)
- [Requirements and readiness checklist](../../../specs/002-compare-broker-recovery/checklists/requirements.md) · [Broker evidence contract](../../../specs/002-compare-broker-recovery/contracts/comparison-evidence.md)

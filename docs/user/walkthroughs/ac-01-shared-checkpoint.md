# AC-01 Witness the same crash boundary on both brokers

Follow one protected trial on each broker through the outer database commit, the supervisor’s checkpoint and the first worker’s confirmed exit.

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

1. Seed 10 units of item `stock` with zero reservations in each fresh trial.
2. Send event `event-1` for operation `intent-1` to reserve one unit.
3. Select the two protected slots, with the same `postcommit-preack` checkpoint on RabbitMQ and JetStream. [Inventory fixture](../../../scenarios/inventory.json)

## Run the case

A fresh comparison always runs four slots. To record one, use the owned project and a new `inventory` child under the output parent.

```sh
.venv/bin/retry-lab compare-brokers --project "$LAB_PROJECT" --output "$LAB_EXPORT/inventory"
```

To inspect the recorded run, select the lines below. For a fresh run, change `EVIDENCE_DIR` to `"$LAB_EXPORT/inventory"` and use the same command.

```sh
EVIDENCE_DIR=evidence/broker-comparison/complete
for broker in rabbitmq jetstream; do
  printf '%s\n' "$broker"
  sed -n '7,11p' "$EVIDENCE_DIR/trials/$broker/protected.jsonl"
done
```

In each retained trace, observation 7 shows the outer commit, 9 names the checkpoint and 10 independently reads stock 9 and one reservation while the worker is parked. Observation 11 confirms forced exit of that same worker. The acknowledgment attempt appears later, at 16, from the replacement worker. [RabbitMQ protected trace](../../../evidence/broker-comparison/complete/trials/rabbitmq/protected.jsonl) · [JetStream protected trace](../../../evidence/broker-comparison/complete/trials/jetstream/protected.jsonl)

![Retained protected traces showing the outer commit, checkpoint readback and forced exit in order](../../../assets/ui/walkthroughs/broker-comparison/ac-01.png)

## Completion and cleanup

**Effect:** Both protected trials committed one reservation before the first worker exited. The first workers reached the checkpoint and stopped. The replacement workers later attempted acknowledgment.

**Cleanup:** After a live run, reset the exact project you launched and keep its export for review. Recorded review uses the retained bundle and starts no services.

```sh
.venv/bin/retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

## Known gaps and evidence

**Recovery:** If the checkpoint, independent readback or confirmed exit is missing, keep the trace and check the last observed phase. Follow the recovery instructions before a new comparison. [Recovery instructions](../recovery.md)

The retained protected run IDs are `72e5a4a081be49f9bf6be602ed6445f4` for RabbitMQ and `60cbf20270b94603a5c2db37076eaaf9` for JetStream. The recorded comparison ran from clean revision `087694e380544bde45a803f9e8055bc105ba52ff` on macOS ARM64 with CPython 3.11.13. [Qualification and artifact hashes](../../../evidence/broker-comparison/qualification.json)

## References

- [US1 and AC-01](../../../specs/002-compare-broker-recovery/spec.md#user-story-1--verify-protected-recovery-across-both-brokers-p1) · [Shared supervisor](../../../src/retry_lab/runner.py)
- [Requirements and readiness checklist](../../../specs/002-compare-broker-recovery/checklists/requirements.md) · [Broker evidence contract](../../../specs/002-compare-broker-recovery/contracts/comparison-evidence.md)

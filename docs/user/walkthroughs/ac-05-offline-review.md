# AC-05 · Review the four trials offline

For a reviewer or demo producer checking the broker comparison after teardown. The retained comparison `3399582e63484d5387ffb558a92f439e` was captured at clean revision `087694e380544bde45a803f9e8055bc105ba52ff`. [Specification](../../../specs/002-compare-broker-recovery/spec.md) · [Qualification](../../../evidence/broker-comparison/qualification.json)

## Arrange the workspace

**Step 0.** Use CPython 3.11 and the baseline locked install from the checkout root. Offline review also passed with the optional broker client absent. Keep the comparison directory together with its manifests, traces, and report. [Quickstart](../../../specs/002-compare-broker-recovery/quickstart.md)

```sh
uv sync --locked --python 3.11 --no-python-downloads
```

## Launch the lab

**Step 1.** Select the retained complete directory. Its producing project was reset before the offline check. If reviewing a fresh export, complete the exact-name reset first. [Scoped reset](ac-08-scoped-reset.md)

```sh
LAB_BUNDLE=evidence/broker-comparison/complete
```

## Synthetic sample data

1. The request reserves one unit of the invented stock item. Each trial starts with 10 units and zero reservations. [Inventory fixture](../../../scenarios/inventory.json)
2. The retained index covers two modes for each broker. Each trial has its own run ID, manifest, and trace. [Complete comparison index](../../../evidence/broker-comparison/complete/comparison.json)

## Run the case

**Step 2.** Run the standalone report and check for exit `0`, `status: verified`, and `view: recorded_replay`.

```sh
replay_rc=0
.venv/bin/retry-lab report --input "$LAB_BUNDLE" || replay_rc=$?
test "$replay_rc" -eq 0
```

In each reported trial follow its proof references to the publisher attempt and acceptance, original worker checkpoint and exit, replacement delivery and acknowledgment attempt, and the independent PostgreSQL rows. In this capture observations 2, 10, and 18 hold the initial, checkpoint, and recovery readbacks. Both protected trials kept one reservation and stock 9 and returned their own original reservation ID. Both naïve trials ended with stock 8 and two reservations. JetStream recorded a broker receipt for the replacement acknowledgment. RabbitMQ recorded an attempt with receipt unknown. [All four trace references](../../../evidence/broker-comparison/complete/report.md)

![Rendered terminal excerpt of all four verified trials after teardown, with proof references and a successful report exit](../../../assets/ui/walkthroughs/broker-comparison/ac-05.png)

## Completion and cleanup

**Effect:** The reader verified the complete comparison after teardown. The same bundle also passed offline review using the baseline install. [Executed checks](../../../evidence/broker-comparison/qualification.json)

**Cleanup:** Preserve the bundle and its original hashes. The report command reads the existing files and requires only the baseline checkout and dependencies.

## Known gaps and evidence

**Recovery:** If replay returns `2`, keep the bundle together and inspect the reported slot and integrity gap. A fresh live capture belongs in a new output directory. [Incomplete-trial review](ac-06-incomplete-trial.md)

The evidence covers the local macOS ARM64 qualification host. Human reviewer and Support/Admin acceptance remain pending. [Persona trace index](../../internal/persona-story-test-index.md)

## References

- [Complete recorded report](../../../evidence/broker-comparison/complete/report.md)
- [CLI contract](../../../specs/002-compare-broker-recovery/contracts/runner-cli.md)
- [Evidence contract](../../../specs/002-compare-broker-recovery/contracts/comparison-evidence.md)

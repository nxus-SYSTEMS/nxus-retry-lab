# AC-08 · Reset the exact owned project and preserve its evidence

For an operator or reviewer checking local cleanup. The clean comparison at `087694e380544bde45a803f9e8055bc105ba52ff` was reset and verified offline. The live acceptance test also checked refusal from an unrelated checkout and preserved a separate baseline project through the comparison reset. [Qualification](../../../evidence/broker-comparison/qualification.json) · [Live acceptance](../../../tests/acceptance/test_broker_comparison.py)

## Arrange the workspace

**Step 0.** Use a clean reviewed checkout with CPython 3.11, the locked comparison extra, and the pinned local images. Keep the selected checkout and local Docker context through reset. Set up a fresh output parent outside the checkout. [Quickstart](../../../specs/002-compare-broker-recovery/quickstart.md)

## Launch the lab

**Step 1.** Start a new owned comparison project and export its inventory comparison.

```sh
LAB_PROJECT="retry-brokers-$(.venv/bin/python -c 'from uuid import uuid4; print(uuid4().hex[:12])')"
LAB_EXPORT=$(mktemp -d /tmp/retry-brokers-reset.XXXXXXXX)
.venv/bin/retry-lab start --project "$LAB_PROJECT" --profile broker-comparison
.venv/bin/retry-lab compare-brokers --project "$LAB_PROJECT" --output "$LAB_EXPORT/inventory"
```

## Synthetic sample data

1. The comparison project hosts the four inventory trials with the ten-unit seed and one-unit request. The export lives outside the checkout. [Inventory fixture](../../../scenarios/inventory.json)
2. The acceptance test also starts a separate disposable baseline project and captures both resource inventories and the comparison export bytes. [Acceptance test](../../../tests/acceptance/test_broker_comparison.py)

## Run the case

**Step 2.** Reset the comparison project using the exact project name in both arguments. Review the displayed scope of three containers, one network, and three volumes, then read the preserved export.

```sh
.venv/bin/retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT" &&
  .venv/bin/retry-lab report --input "$LAB_EXPORT/inventory"
```

To exercise the peer-project and wrong-checkout checks, run the acceptance test below. Its projects are separate from your demonstration project. The wrong-checkout reset returned `1`. The valid reset removed the comparison project, and the test checked that the peer's five resource identities and the export bytes were unchanged before the peer's own cleanup. [Executed test](../../../tests/acceptance/test_broker_comparison.py)

```sh
.venv/bin/python -m pytest -q tests/acceptance/test_broker_comparison.py \
  -k test_full_cli_comparison_retains_four_independently_verified_trials
```

![Rendered terminal excerpt of the reset of the exact named project and a successful offline replay of the preserved comparison export](../../../assets/ui/walkthroughs/broker-comparison/ac-08.png)

## Completion and cleanup

**Effect:** The named comparison project's seven resources were removed. The separate baseline project's inventory and comparison export bytes were preserved, and replay returned `0`. [Qualification](../../../evidence/broker-comparison/qualification.json)

**Cleanup:** Keep the exported evidence with its original comparison index. The acceptance fixture performs its own bounded cleanup for the separate test projects. [CLI ownership contract](../../../specs/002-compare-broker-recovery/contracts/runner-cli.md)

## Known gaps and evidence

**Recovery:** If ownership is refused, return to the original checkout and selected local Docker context. Keep the private ownership record until reset succeeds. For a timeout, preserve the export and retry only the exact project whose scope can be verified. [Recovery guide](../recovery.md)

The reset observations come from the qualified local macOS ARM64 host. Human Support/Admin acceptance remains pending. [Persona trace index](../../internal/persona-story-test-index.md)

## References

- [AC-08 specification](../../../specs/002-compare-broker-recovery/spec.md)
- [Ownership and reset implementation](../../../src/retry_lab/environment.py)
- [Offline review after reset](ac-05-offline-review.md)

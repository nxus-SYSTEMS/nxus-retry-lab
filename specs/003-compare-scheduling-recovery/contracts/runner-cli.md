# Contract · Scheduling comparison CLI

[Feature scope](../spec.md) · [Validation guide](../quickstart.md) · [Evidence contract](comparison-evidence.md)

| Command | Planned behavior |
| --- | --- |
| `retry-lab start --project NAME --profile broker-comparison` | Use the existing local three-service profile and scoped ownership. |
| `retry-lab compare-brokers --project NAME --output DIRECTORY [--scenario inventory\|scheduling]` | Default to inventory, including the established invocation and output schema. With `--scenario scheduling`, execute the four-slot scheduling comparison against the existing local profile using the fixed A07 fixture and post-commit, pre-acknowledgment failpoint. |
| `retry-lab report --input DIRECTORY_OR_INDEX` | Recompute a v1 or v2 verdict from the contained bundle without opening broker or booking services. Label the result `recorded_replay`. Scheduling replay carries typed appointment and allocation proof. |
| `retry-lab reset --project NAME --confirm NAME` | Keep the exact-name confirmation, checkout ownership checks, and project-scoped cleanup. Preserve the evidence and unrelated resources. |

The selector adds scheduling to the comparison command. Existing `run`, `compare`, and the default `start` keep their RabbitMQ-only contracts. An explicit `--scenario inventory` and an omitted selector use the same canonical inventory invocation in evidence. Scheduling records `scenario: scheduling` in its normalized invocation arguments. Require a fresh output directory whose existing parent is outside the checkout. Reject an invalid or in-checkout destination before acquiring project resources or creating the export. Confirm ownership and the comparison profile before creating the export. Hold the shared owned-project lock through trials and finalization.

Use the [existing comparison phase budgets](../../002-compare-broker-recovery/contracts/runner-cli.md#deadlines-and-incomplete-runs), including 60 seconds for readiness, two separately attributed worker exits within their existing phase bounds, 45 seconds for replacement redelivery, 150 seconds per trial, 5 seconds for safety cleanup and 15 seconds for reset. Continue another independent slot only while its owned project and source can still be verified. Report affected phases and reasons when proof is incomplete. Send useful progress to stderr and structured output to stdout.

| Exit | Meaning |
| --- | --- |
| 0 | The command succeeded or the evidence verifies the comparison. |
| 1 | Invalid input, ownership or profile refusal, or a comparison with complete matched proof and a demonstrated contradiction. |
| 2 | A comparison with missing, unmatched, or unverifiable evidence, or an operational readiness timeout. A valid offline report request for unavailable evidence also returns 2. |

The deliberate checkpoint omission is exercised through a test-only live acceptance path in a separate local project. It uses the normal v2 writer and offline reader. The public command always expects the full matched comparison.

# Contract · Local broker comparison commands

[Feature scope](../spec.md) · [Quickstart](../quickstart.md) · [Evidence contract](comparison-evidence.md)

## Commands

| Command | Inputs and behavior |
| --- | --- |
| `retry-lab start --project NAME --profile broker-comparison` | Start the owned RabbitMQ, JetStream and PostgreSQL services. Report project name, selected profile, bounded readiness diagnostics and loopback endpoints. A start without the new profile keeps the existing RabbitMQ and PostgreSQL mode. |
| `retry-lab compare-brokers --project NAME --output DIRECTORY` | Run protected and naïve inventory once per broker with a fresh comparison ID, the baseline fixture and the post-commit, pre-acknowledgment fault. After a failed or incomplete trial, attempt other independent slots while the owned environment is usable. Retain completed observations and explain any unstarted slots. |
| `retry-lab report --input COMPARISON_DIRECTORY_OR_INDEX` | Open a v1 or v2 comparison directory or index path and recompute the recorded verdict offline. For v2, show all four slots for a valid index, phase and reason for gaps, independently established contradictions, and relative proof references. |
| `retry-lab reset --project NAME --confirm NAME` | Show the exact resources and confirm the project name and ownership before removal. Use the stored profile to verify the expected service and volume names. Keep exports available after teardown. |
| Existing `run` and `compare` commands | Continue to run the established RabbitMQ scenarios and produce v1 records, including scheduling. |

The new profile adds one owned NATS service and one data volume to the existing project network. Require the same local socket, loopback checks, random project-specific credentials, exact resource verification and configuration handling as the existing lab. Keep credentials in private, ignored project state. Verify JetStream through its authenticated account-info request as well as the loopback client connection. Keep monitoring endpoints unpublished. Version the private profile record. A stored legacy project without a profile identifier is interpreted as the existing two-service profile after its ownership and resource checks pass. A comparison requires a previously started comparison-profile project and a fresh output child under an existing parent outside the resolved checkout. Validate the fixture and output scope, then verify the stored profile and exact ownership before claiming the output directory. Hold the existing per-project operation lock through readiness, trial cleanup and export. A concurrent comparison or reset of that project returns an ownership/operation refusal without removing resources. Use the exact stored project scope for any readiness recheck between slots.

## Deadlines and incomplete runs

| Phase | Initial bounds |
| --- | --- |
| Whole project readiness | 60 seconds after pre-provisioning the pinned images |
| Initialization and each independent readback | 5 seconds per phase, including each connection and its queries. Read initial, checkpoint, and final state on connections independent of the worker. |
| Publish | 10 seconds including the acceptance response |
| Worker readiness and first delivery | 15 seconds each. Apply the readiness cap to both workers and the first-delivery cap to the original worker. |
| Commit, result and checkpoint | One shared 15-second window |
| Worker exit | 5 seconds for each exit, including confirmation of the first forced exit. |
| Replacement redelivery | Up to 45 seconds from replacement readiness, with an initial JetStream acknowledgment wait of 30 seconds |
| Replacement handling and acknowledgment attempt | A combined 15-second phase, with the optional JetStream server confirmation capped inside it |
| Trial and cleanup | A 150-second monotonic trial ceiling, with separate safety cleanup capped at 5 seconds. Scope reset receives 15 seconds. |

Use one monotonic deadline per phase. Clamp actual waits to the remaining trial time and keep safety cleanup on its separate budget. The replacement handle/ack phase begins at matching redelivery and shares one deadline across the application result, acknowledgment call, and optional confirmation. Read final state under its own bounded phase. A service-readiness timeout after ownership is established but before the first slot writes a partial comparison with four unstarted slots. On service loss during a trial, continue independent slots only if the same owned scope is usable within the readiness budget. Preserve prior evidence and give a safe recovery action for the named phase. Keep a single publish attempt even when acceptance is uncertain. Flush human progress to stderr before blocking work and keep the structured result on stdout.

## Results

- Exit `0` after a successful operational command or a verified comparison.
- Exit `1` for invalid command input, an invalid profile or refused ownership/operation, or a contradiction in complete matched evidence. Reject invalid profile, ownership, or output scope before running trials. Human-readable output identifies which case occurred.
- Exit `2` for operational readiness timeout or missing, unmatched, or unverifiable proof. A missing or unreadable index supplied through a valid report invocation is unavailable evidence. Preserve independently supported contradictions when the aggregate result is incomplete.

See the [comparison evidence contract](comparison-evidence.md) for the fields that support these statuses.

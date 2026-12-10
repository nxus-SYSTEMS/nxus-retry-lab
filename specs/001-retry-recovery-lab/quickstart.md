# Quickstart and acceptance guide

These are **planned** operator commands for the implementation. Use them for a clean-checkout run only after the package, Compose profile, and fixtures have been built. The outcomes below are expected results, and no experiment ran during Stage 3.

## Prepare a fresh local workspace

Use an installed CPython 3.11 interpreter, uv, Git, and Docker Compose v2. Resolve and fetch the declared lock and pinned service images in the normal build setup. No factory repo, model, cloud login, or external service is needed to run the experiment once those dependencies are available locally. Use a clean reviewed source revision and a unique short project name. Write each invocation under a fresh output root outside the checkout. From that checkout:

```sh
uv run --no-python-downloads --python 3.11 --locked python --version
uv sync --no-python-downloads --python 3.11 --locked
docker compose version

LAB_PROJECT=nxus-retry-lab-review-a1
REVIEW_OUT=$(mktemp -d "${TMPDIR:-/tmp}/nxus-retry-review.XXXXXXXX")
uv run --locked retry-lab start --project "$LAB_PROJECT"
```

Choose a different fresh suffix if the example is already in use. Expect the start command to confirm the owned Compose project, resolved local endpoints, and readiness within the planned budget or fail with the phase that did not complete.

## Prove inventory first

```sh
uv run --locked pytest tests/acceptance/test_rabbitmq_inventory.py -q
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario inventory --output "$REVIEW_OUT/inventory"
uv run --locked retry-lab report --input "$REVIEW_OUT/inventory"
```

Tests provision and clean their own isolated project fixtures. On the comparison, observe the first commit and 9 units in stock while the worker is held before acknowledgment. The report must show the original delivery and its broker-marked redelivery, one confirmed publish per mode, and independent readback of stock and reservations. Expect naïve to finish at 8 units with two reservations. Expect protected to finish at 9 with one reservation and the original reservation ID. A03–A06 cover fresh intent, terminal conflict followed by a valid delivery, rollback before commit, and two-worker intent contention. [Acceptance conditions](spec.md#user-scenarios--testing)

## Prove scheduling on the same harness

```sh
uv run --locked pytest tests/acceptance/test_rabbitmq_scheduling.py -q
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario scheduling --output "$REVIEW_OUT/scheduling"
uv run --locked retry-lab report --input "$REVIEW_OUT/scheduling"
```

Expect one appointment and its original allocations in both comparison legs. The naïve retry reports `resource_conflict` and protected returns the identical successful appointment ID. Cover actual contention by sharing only one capacity dimension per test, plus cross-location provider contention, the allowed adjacent slot, and a changed, otherwise available slot under the same operation ID. Confirm zero partial allocations.

## Review evidence offline and reset

Use the test-only harness to produce a separate actual incomplete comparison in its own project. The test owns that project’s scoped cleanup. Reset the successful-run project using the exact owned name, then review all three output directories without services.

```sh
RETRY_LAB_EVIDENCE_DIR="$REVIEW_OUT/incomplete" \
  uv run --locked pytest tests/acceptance/test_rabbitmq_evidence.py -q -k test_incomplete_live_run
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
uv run --locked retry-lab report --input "$REVIEW_OUT/inventory"
uv run --locked retry-lab report --input "$REVIEW_OUT/scheduling"
report_rc=0
uv run --locked retry-lab report --input "$REVIEW_OUT/incomplete" || report_rc=$?
test "$report_rc" -eq 2
uv run --locked pytest tests/test_trace_report.py -q
```

A10 requires the actual incomplete run. The negative trace fixture tests the verifier separately. Review the missing checkpoint phase and exit `2` before accepting the incomplete comparison as diagnostic evidence. Promote a reviewed verified capture separately from `$REVIEW_OUT` into the retained `evidence/` tree, preserving relative paths, hashes, and the original execution revision. To inspect a previously retained capture, point `report` at it without writing to that directory. Require the report to reject missing checkpoint or redelivery evidence and fixture values substituted for independent reads. Confirm reset changed only its owned resources and preserved exports. Never force cleanup when ownership is unclear. If a publish, commit, crash, or redelivery could not be confirmed, keep the partial report, inspect the original run before retrying, and start a fresh namespace for a clean comparison. [CLI contract](contracts/runner-cli.md) · [Evidence contract](contracts/message-evidence.md)

During implementation verification, also run the existing bootstrap compatibility checks using the verified 3.11 environment. These exercise the starter only.

```sh
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=src .venv/bin/python -m poc_demo --scenario success
PYTHONPATH=src .venv/bin/python -m poc_demo --scenario failure
```

Assemble the first producer handoff from the verified inventory comparison. Add scheduling only after its proof. Link retained traces and reviewed visuals to the relevant source revision and observations. [Producer package requirements](spec.md#functional-requirements)

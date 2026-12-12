# Quickstart · Cross-broker scheduling validation

Use this guide to qualify the scheduling comparison once it is implemented. [Feature scope](spec.md) · [CLI contract](contracts/runner-cli.md) · [Expected evidence](contracts/comparison-evidence.md)

## Prepare a reviewed local checkout

Use the same clean checkout and local Unix-socket Docker context through reset. Install the locked comparison extra with an existing CPython 3.11 interpreter. Verify the pinned RabbitMQ, JetStream and PostgreSQL images on the selected local engine. [Interpreter and image setup](../../docs/demo-runbook.md#compare-rabbitmq-and-jetstream)

## Run and replay the matched comparison

Run the block from the reviewed checkout. It creates a project name and a fresh private export parent under `/tmp`. If the comparison exits early, it still attempts exact-name reset. Keep the printed export path. If startup or reset fails, use the printed project name and the recovery instructions before claiming offline verification. [Scoped reset and recovery](../../docs/demo-runbook.md#start-compare-and-reset-the-comparison-project)

```sh
(
  set -eu
  checkout_status=$(git status --porcelain --untracked-files=all)
  test -z "$checkout_status" || { printf '%s\n' 'Use a clean reviewed checkout.' >&2; exit 1; }
  git rev-parse HEAD
  uv sync --locked --extra broker-comparison --python 3.11 --no-python-downloads
  .venv/bin/python -c 'import sys; assert sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 11)'
  unset DOCKER_HOST DOCKER_CONTEXT

  LAB_PROJECT="retry-sched-$(.venv/bin/python -c 'from uuid import uuid4; print(uuid4().hex[:12])')"
  LAB_EXPORT=$(mktemp -d /tmp/retry-sched.XXXXXXXX)
  printf 'Project %s\nExport parent %s\n' "$LAB_PROJECT" "$LAB_EXPORT"
  .venv/bin/retry-lab start --project "$LAB_PROJECT" --profile broker-comparison
  comparison_status=0
  .venv/bin/retry-lab compare-brokers --project "$LAB_PROJECT" --scenario scheduling \
    --output "$LAB_EXPORT/scheduling" || comparison_status=$?
  .venv/bin/retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
  if [ "$comparison_status" -ne 0 ]; then
    printf 'Comparison exited %s. Check the reported phase and retain available evidence.\n' "$comparison_status" >&2
    exit "$comparison_status"
  fi
  .venv/bin/retry-lab report --input "$LAB_EXPORT/scheduling"

  # Capture a separate real JetStream trial and reset its test-owned project.
  RETRY_LAB_SCHEDULING_EVIDENCE_DIR="$LAB_EXPORT/incomplete-scheduling" \
    .venv/bin/python -m pytest -q \
    tests/acceptance/test_scheduling_broker_comparison.py::test_missing_jetstream_scheduling_checkpoint
  check_incomplete_replay() {
    if [ ! -f "$LAB_EXPORT/incomplete-scheduling/comparison.json" ]; then
      printf '%s\n' 'The live test did not export an incomplete comparison.' >&2
      return 1
    fi
    replay_status=0
    .venv/bin/retry-lab report --input "$LAB_EXPORT/incomplete-scheduling" || replay_status=$?
    if [ "$replay_status" -ne 2 ]; then
      printf 'Expected incomplete replay exit 2, got %s.\n' "$replay_status" >&2
      return 1
    fi
  }
  check_incomplete_replay

  # Repeat both offline reviews with the optional NATS client absent.
  uv sync --locked --python 3.11 --no-python-downloads
  .venv/bin/python -c 'from importlib.util import find_spec; assert find_spec("nats") is None'
  .venv/bin/retry-lab report --input "$LAB_EXPORT/scheduling"
  check_incomplete_replay
)
```

Expect exit 0 and a `recorded_replay` result with four verified trials and a verified aggregate. Each trial should show an empty independent read before the accepted publication, a commit and independent readback before the original acknowledgment, the confirmed original exit, broker-specific evidence of redelivery, and the replacement acknowledgment attempt. Compare complete checkpoint and recovery rows. Each trial keeps its original appointment and the same four resource allocations after recovery. Protected replay returns the original appointment ID. Naïve replay reports `resource_conflict` without a new booking or allocation.

## Review the real incomplete trial

The scheduling-only test owns and resets a separate local project with one protected JetStream scheduling trial. It withholds the checkpoint observation and exports the available evidence before reset. The other three slots are intentionally unstarted. The exported index must exist before replay. In both replay environments, check for exit 2 and a `recorded_replay` result that names the missing checkpoint, leaves the final outcome unknown, and preserves attributable observations.

For the contradiction path, exercise the labeled synthetic verifier case with otherwise complete evidence and expect exit 1. The separate Option B synthetic missing-proof exercise remains deferred.

## Regress the baseline and retain proof

```sh
(
  set -eu
  uv sync --locked --python 3.11 --no-python-downloads
  .venv/bin/python -c 'from importlib.util import find_spec; assert find_spec("nats") is None'
  PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
  PYTHONPATH=src .venv/bin/python -m poc_demo --scenario success
  PYTHONPATH=src .venv/bin/python -m poc_demo --scenario failure
  .venv/bin/python -m pytest -q -p no:cacheprovider tests --ignore=tests/acceptance
  uv sync --locked --extra broker-comparison --python 3.11 --no-python-downloads
  .venv/bin/python -m pytest -q -p no:cacheprovider tests --ignore=tests/acceptance
  .venv/bin/python -m pytest -q tests/acceptance
)
```

Verify the live RabbitMQ scheduling A07–A09 controls and the existing inventory workflows. Separately replay archived RabbitMQ scheduling and inventory v1 and cross-broker inventory v2, and compare their verdicts with the retained execution records. For `start`, `compare-brokers --scenario scheduling`, and scoped `reset`, record host and load, exact invocation, and time to first useful flushed progress. Record readiness, recovery, and teardown durations separately. Check that the clean scheduling run records its fixture, revision, and image and dependency identities. Retain exact complete and incomplete bundle bytes and their hashes from before and after scoped reset. Review exported fields for private data and verify the documented paths and links. [Scheduling baseline](../../evidence/scheduling/report.md) · [Inventory comparison qualification](../../evidence/broker-comparison/phase-9/qualification.json) · [Walkthrough contract](../../tools/poc-docs/CONTRACT.md)

# Quickstart · Planned end-to-end validation

These commands describe the planned Stage 3 interface. Use them after the comparison profile and command have been implemented. [CLI contract](contracts/runner-cli.md) · [Evidence contract](contracts/comparison-evidence.md)

## Prepare a reviewed local checkout

Use a clean reviewed revision with CPython 3.11, `uv`, Git, and the local Docker Engine and Compose plugin. Use the reviewed checkout throughout the run and reset. Provision the pinned RabbitMQ, PostgreSQL and NATS images from its Compose file onto the same local engine. Verify digests and platform before launch, and stop if the cleanliness or interpreter check fails. [Existing local image setup procedure](../../docs/demo-runbook.md#prepare-the-worktree-and-local-images)

```sh
test -z "$(git status --porcelain --untracked-files=all)"
git rev-parse HEAD
uv sync --locked --extra broker-comparison --python 3.11 --no-python-downloads
.venv/bin/python -c 'import platform, sys; assert platform.python_implementation() == "CPython" and sys.version_info[:2] == (3, 11); print(platform.python_version())'
```

## Run and reset the four-slot comparison

Use a project name you own and keep output outside the checkout.

```sh
LAB_PROJECT="retry-brokers-$(.venv/bin/python -c 'from uuid import uuid4; print(uuid4().hex[:12])')"
LAB_EXPORT=$(mktemp -d /tmp/retry-brokers.XXXXXXXX)
.venv/bin/retry-lab start --project "$LAB_PROJECT" --profile broker-comparison
.venv/bin/retry-lab compare-brokers --project "$LAB_PROJECT" --output "$LAB_EXPORT/inventory"
.venv/bin/retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
.venv/bin/retry-lab report --input "$LAB_EXPORT/inventory"
```

For each broker, follow the independent initial read of ten units and zero reservations, publication, first delivery, commit, independent checkpoint readback, forced exit, replacement redelivery, acknowledgment attempt, and independent final readback. The initial checkpoint has stock 9 and one reservation in all four trials. The protected trials retain that reservation and return the original ID. The naïve trials finish at stock 8 with two distinct reservations. Confirm the report exits 0 after reset. The recorded redelivery or server confirmation facts can differ by broker. A JetStream wait before its second delivery is expected while the first acknowledgment deadline expires. [Expected proof and failure handling](spec.md#success-criteria)

## Exercise incomplete proof and existing flows

The test-only harness runs one protected trial against real JetStream and PostgreSQL in its own project. It withholds the checkpoint observation, preserves the trace in a v2 comparison bundle, records the other three slots as intentionally unstarted, and resets its owned resources. A regular CLI run uses the full four-slot matrix. Use the planned test selector and external export path after implementation.

```sh
RETRY_LAB_COMPARISON_EVIDENCE_DIR="$LAB_EXPORT/incomplete" \
  .venv/bin/python -m pytest -q tests/acceptance/test_broker_comparison.py \
  -k test_missing_jetstream_checkpoint
replay_status=0
.venv/bin/retry-lab report --input "$LAB_EXPORT/incomplete" || replay_status=$?
test "$replay_status" -eq 2
```

The replay identifies the JetStream protected slot, its missing checkpoint, and unknown final outcome. Exercise the fully observed contradiction with a labeled synthetic bundle in the service-free verifier tests and confirm exit 1.

The service-free suite should also cover mismatched modes and identities, tampered evidence, recorded acknowledgment without broker confirmation, and safe reset refusal. Run the real RabbitMQ and legacy replay regressions alongside the new comparison. The existing starter checks remain useful for scaffold compatibility. [Alpha runbook](../../docs/demo-runbook.md)

```sh
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=src .venv/bin/python -m poc_demo --scenario success
PYTHONPATH=src .venv/bin/python -m poc_demo --scenario failure
.venv/bin/python -m pytest -q tests --ignore=tests/acceptance
.venv/bin/python -m pytest -q tests/acceptance
```

## Retain and review evidence

Export the complete and incomplete bundles outside the checkout, then review them and retain their original bytes. Record the clean execution revision, host and broker image identities, actual phase timings, and hashes of the exercised inputs and exported artifacts. Keep the execution revision when documenting the runs from a later handoff revision. The retained report must identify recorded replay. Use synthetic data in screenshots or walkthroughs, and keep only reviewed public paths and facts in the capture. Diagnose timeouts from the last observed phase and use the named project reset instructions. [Walkthrough contract](../../tools/poc-docs/CONTRACT.md)

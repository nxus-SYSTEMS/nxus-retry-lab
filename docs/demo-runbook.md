# Retry lab demo runbook

Use this runbook from the root of a fresh local worktree at a reviewed commit that includes the offline `report` command. The retained comparisons record successful inventory and scheduling runs. The clean-checkout run reproduced both comparisons, verified them after scoped reset, and classified a separate partial run as incomplete. [A10 clean-checkout result](../evidence/qualification/clean-checkout.json)

For the four-slot inventory comparison with RabbitMQ and JetStream, follow [the comparison workflow](#compare-rabbitmq-and-jetstream). The original RabbitMQ inventory and scheduling procedure starts below.

## Prepare the worktree and local images

Install CPython 3.11, uv, Git, Docker Engine and the Docker Compose v2 CLI plugin. Docker Desktop supplies the engine and plugin on macOS. Use Docker’s selected local Unix-socket context. In a dedicated shell for the demo, clear Docker host/context overrides and check the reviewed source and interpreter before starting the lab.

```sh
test -z "$(git status --porcelain --untracked-files=all)"
git rev-parse HEAD
uv sync --locked --python 3.11 --no-python-downloads
uv run --locked --offline --python 3.11 --no-python-downloads python -c \
  'import platform, sys; assert platform.python_implementation() == "CPython" and sys.version_info[:2] == (3, 11); print(platform.python_version())'
unset DOCKER_HOST DOCKER_CONTEXT
docker compose version
```

Stop setup if the worktree check or interpreter verification fails. Provision the two [pinned public images](../compose.yaml) once on the selected local engine before starting the experiment. The empty Docker CLI configuration keeps the public pulls independent of stored registry credentials.

```sh
(
  set -eu
  lab_context=$(docker context show)
  lab_socket=$(docker context inspect "$lab_context" --format '{{ .Endpoints.docker.Host }}')
  case "$lab_socket" in
    unix:///*) ;;
    *) printf '%s\n' 'Select a local Docker Unix-socket context.' >&2; exit 1 ;;
  esac
  public_config=$(mktemp -d /tmp/nxus-retry-public.XXXXXXXX)
  trap 'rmdir "$public_config"' EXIT
  docker --config "$public_config" --host "$lab_socket" pull \
    docker.io/library/rabbitmq:4.3.8-alpine@sha256:e1fe6a0e703f0e6a94bfdeb8b2dc65e2531d721973f4b5bd52e4acc704ad019a
  docker --config "$public_config" --host "$lab_socket" pull \
    docker.io/library/postgres:17.12-bookworm@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
)
```

After provisioning, the runtime uses the local Docker engine and the two local services. The lab starts with image pulls disabled. The following commands also put uv in offline mode for this shell.

## Start the lab and run both comparisons

Keep the same checkout and shell through reset. Create a private parent directory outside the worktree. Each comparison creates its own child directory, which must be absent before you run it.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
REVIEW_OUT=$(mktemp -d /tmp/nxus-retry-review.XXXXXXXX)
LAB_PROJECT=$(uv run --locked python -c 'from uuid import uuid4; print("review-" + uuid4().hex)')
uv run --locked retry-lab start --project "$LAB_PROJECT"
```

Continue when start reports the project as `ready` and displays two resolved loopback endpoints. It generates private, disposable credentials for this project. Keep its ignored ownership configuration in place until reset completes.

### Run one leg

After start reports `ready`, run the protected inventory leg with the named post-commit, pre-acknowledgment checkpoint. Use a fresh child path under the existing output parent outside the checkout.

```sh
uv run --locked retry-lab run --project "$LAB_PROJECT" --scenario inventory   --mode protected --fault postcommit-preack --output "$REVIEW_OUT/inventory-protected-leg"
```

The standalone output directory contains `protected.jsonl`, the ordered trace with the checkpoint and readbacks, and `protected.manifest.json`, which records the run ID, result, readback references, and trace SHA-256. Review those two files directly. Use a matched `compare` directory as input to the offline `report` command.

If you ran only this leg, proceed to [scoped reset](#reset-the-owned-project). The two files remain available for review after reset.

### Run both matched comparisons

```sh
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario inventory \
  --output "$REVIEW_OUT/inventory"
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario scheduling \
  --output "$REVIEW_OUT/scheduling"
```

Use the retained observations as a reference when reading the fresh comparisons.

| Comparison | Retained execution | Observed outcome |
| --- | --- | --- |
| Inventory A01–A02 | `475ad67` · [Evidence index](../evidence/inventory/comparison.json) · [Readback summary](../evidence/inventory/report.md) | Both legs had stock 9 and one reservation at the checkpoint. After redelivery, naïve ended at stock 8 with two reservations. Protected ended at stock 9 with one reservation and returned the original ID. |
| Scheduling A07 | `42ac32f` · [Evidence index](../evidence/scheduling/comparison.json) · [Readback summary](../evidence/scheduling/report.md) | Independent reads in each leg found the original appointment and its four allocations at the checkpoint and after recovery. The naïve redelivery returned `resource_conflict`. Protected returned the original appointment ID. |

The additional retained tests cover fresh intent, conflict and continuation, rollback, and concurrent claims for inventory, plus capacity contention, adjacent slots, and changed-slot identity conflict for scheduling. [Inventory A03–A06](../evidence/inventory/identity-verification.json) · [Scheduling A08–A09](../evidence/scheduling/capacity-verification.json)

## Capture the incomplete run and reset

While Docker is available, run the test-only checkpoint-loss case. It starts a separate test-owned project, withholds the supervisor’s checkpoint observation, and exports its partial inventory comparison before the fixture cleans up that project. It exercises the real worker, broker, and database. The checked-in verifier fixture covers offline validation separately.

```sh
RETRY_LAB_EVIDENCE_DIR="$REVIEW_OUT/incomplete" \
  uv run --locked pytest tests/acceptance/test_rabbitmq_evidence.py -q -k test_incomplete_live_run
```

Keep the partial comparison even if the test fails.

### Reset the owned project

Once the runs finish, reset the project from that worktree by passing its exact name in both arguments. Review the printed project and the list of containers, network, and volumes. The ownership check limits removal to that project and the exports remain under `$REVIEW_OUT`.

```sh
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
```

## Review the evidence offline

Run the same reader after teardown. The inventory and scheduling reports should return `0` when their evidence verifies. The readable incomplete bundle should identify the missing checkpoint and return `2`. Missing, unreadable, or unverifiable required evidence also returns `2`. A fully observed outcome that contradicts the scenario expectation returns `1`. Treat the retained bundles as recorded replay when using them in the demo.

```sh
uv run --locked retry-lab report --input "$REVIEW_OUT/inventory"
uv run --locked retry-lab report --input "$REVIEW_OUT/scheduling"
report_rc=0
uv run --locked retry-lab report --input "$REVIEW_OUT/incomplete" || report_rc=$?
test "$report_rc" -eq 2
```

1. Open each `comparison.json` and follow its relative report, manifest and JSON Lines trace references. The reader checks the referenced hashes.
2. In both complete traces, verify one confirmed persistent publish per leg, the first delivery, the post-commit checkpoint, the forced worker exit, and a replacement worker receiving the original event and operation with the same body digest and the broker’s redelivery flag.
3. Follow the independent readback references at the checkpoint and after recovery. Compare the committed reservation or appointment rows and the recovered result IDs. An acknowledgment attempt records the client action. The broker’s receipt is unknown.
4. In the incomplete trace, identify the last observed phase and the missing checkpoint. Leave unobserved committed effects unknown. Retain the whole bundle and its original source revision if promoting it into reviewed evidence.

To replay an existing bundle, give `report --input` its directory, such as `evidence/inventory` or `evidence/scheduling`. [Evidence format and provenance](../specs/001-retry-recovery-lab/contracts/message-evidence.md)

## Diagnose startup, run, or cleanup failures

- If setup or start fails, check CPython 3.11, the locked environment, Docker’s local context, and both pinned local images. If the project name already exists, choose a new one or use scoped reset only for a project you still own from the same checkout.
- After a run fails or times out, preserve the output and read the last observed trace phase. Check an ambiguous publish or commit against the original run before attempting another comparison. A fresh comparison uses a new output path and new run namespaces.
- If reset refuses ownership, keep the ownership file and investigate from the same checkout and Docker context. Avoid broad Docker cleanup commands. For support, share the lab command name, phase, exit code, source revision, and a reviewed trace excerpt. Keep raw environment dumps, credentials, and private paths out of support messages. [CLI diagnostics](../specs/001-retry-recovery-lab/contracts/runner-cli.md#results-and-deadlines)

## Try one synthetic fixture change

In a disposable copy of the reviewed worktree, change the inventory fixture’s `event-1` and `intent-1` to `event-exercise-1` and `intent-exercise-1`. Use a new project and a fresh output parent, then rerun only the inventory comparison. Verify that both legs share the changed fixture digest, each delivery and its redelivery carry the new IDs, and the stock and reservation counts still match the table above. Reset the exercise project from its own checkout. Keep the modified-worktree capture as diagnostic exercise material. [Inventory fixture](../scenarios/inventory.json)


## Compare RabbitMQ and JetStream

Use the same clean reviewed checkout and local Docker context from setup through reset. Follow the [worktree checks and pinned RabbitMQ and PostgreSQL image setup](#prepare-the-worktree-and-local-images), then enable the extra and provision the third image.

```sh
uv sync --locked --extra broker-comparison --python 3.11 --no-python-downloads
.venv/bin/python -c 'import sys; assert sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 11); print(sys.version.split()[0])'
(
  set -eu
  unset DOCKER_HOST DOCKER_CONTEXT
  lab_context=$(docker context show)
  lab_socket=$(docker context inspect "$lab_context" --format '{{ .Endpoints.docker.Host }}')
  case "$lab_socket" in
    unix:///*) ;;
    *) printf '%s\n' 'Select a local Docker Unix-socket context.' >&2; exit 1 ;;
  esac
  public_config=$(mktemp -d /tmp/nxus-retry-public.XXXXXXXX)
  trap 'rmdir "$public_config"' EXIT
  docker --config "$public_config" --host "$lab_socket" pull \
    docker.io/library/nats:2.15.3-alpine@sha256:24598944c0a44021356e234d5334f5d6a7b0916dc0062db250e171d19ac9bb6f
)
```

The [Compose file](../compose.yaml) identifies the three image digests. The clean live qualification used CPython 3.11.13 on macOS ARM64 and three Linux ARM64 container images. Start verifies the owned scope and authenticated readiness. Keep the private ownership file until reset completes. [Clean qualification](../evidence/broker-comparison/qualification.json)

### Start, compare, and reset the comparison project

Use a new project name and an existing private export parent outside the checkout. The comparison creates its output child.

```sh
unset DOCKER_HOST DOCKER_CONTEXT
LAB_COMPARE_PROJECT="retry-brokers-$(.venv/bin/python -c 'from uuid import uuid4; print(uuid4().hex[:12])')"
LAB_COMPARE_EXPORT=$(mktemp -d /tmp/retry-brokers.XXXXXXXX)
.venv/bin/retry-lab start --project "$LAB_COMPARE_PROJECT" --profile broker-comparison
.venv/bin/retry-lab compare-brokers --project "$LAB_COMPARE_PROJECT" --output "$LAB_COMPARE_EXPORT/inventory"
.venv/bin/retry-lab reset --project "$LAB_COMPARE_PROJECT" --confirm "$LAB_COMPARE_PROJECT"
```

Review the four independent trials. Each began with ten units, reached stock 9 and one reservation at the parked checkpoint, and redelivered the same request after the first worker exited. The naïve results were stock 8 and two distinct reservations. The protected results were stock 9 and one reservation, with the original reservation ID returned on replay. RabbitMQ recorded its redelivery flag. JetStream recorded the same stream sequence and durable consumer with delivery counts 1 and 2. [Recorded four-slot result](../evidence/broker-comparison/complete/report.md)

The clean `compare-brokers` invocation took 62.6 seconds with two 30-second JetStream acknowledgment waits. First progress appeared at 131.3 ms. In that capture first progress for start and reset appeared at 453.5 ms and 680.5 ms, respectively, after the 400 ms guideline. The per-trial ceiling is 150 seconds. [Measured timings](../evidence/broker-comparison/qualification.json) · [Phase limits](../specs/002-compare-broker-recovery/contracts/runner-cli.md#deadlines-and-incomplete-runs)

### Replay the broker comparison

After reset, review the fresh export. To use recorded evidence instead, run the next command against the retained complete bundle. The base locked install is sufficient after teardown.

```sh
.venv/bin/retry-lab report --input "$LAB_COMPARE_EXPORT/inventory"
.venv/bin/retry-lab report --input evidence/broker-comparison/complete

report_rc=0
.venv/bin/retry-lab report --input evidence/broker-comparison/incomplete || report_rc=$?
test "$report_rc" -eq 2
```

The reader recomputes the verdict using the index, contained manifests and traces. The retained checkpoint-loss exercise ran with a real JetStream worker and PostgreSQL. Its offline report identifies the missing checkpoint and leaves the final committed result unknown. Keep export bytes before you diagnose a replay or retry. [Complete index](../evidence/broker-comparison/complete/comparison.json) · [Incomplete index](../evidence/broker-comparison/incomplete/comparison.json) · [Recovery and scoped cleanup](user/recovery.md)

### Team exercise with a synthetic request

In a disposable copy, replace `event-1` and `intent-1` in the [inventory fixture](../scenarios/inventory.json) with `event-exercise-1` and `intent-exercise-1`. Keep starting stock and quantity fixed. Use a new project and export parent, then rerun the four-slot comparison. Look for the changed fixture digest and the exact new event and operation IDs preserved through both deliveries in each trial. Check that the two naïve outcomes still end at stock 8 with two reservations and the two protected outcomes at stock 9 with one. Reset only that exercise project. Label the modified checkout and its export as diagnostic exercise material.

For a compact presentation flow with recorded playback, use the [broker comparison demo script](internal/video-notes.md#broker-comparison-demo-script).

## Compare scheduling on RabbitMQ and JetStream

Use the same owned local comparison profile and clean checkout for all four scheduling trials. Follow the guarded scheduling quickstart for setup, external output, exact-name reset, and offline replay in both locked dependency profiles. Use the project and export values created in the quickstart's guarded block. The omitted selector and explicit ``--scenario inventory`` keep the established inventory workflow. [Scheduling quickstart](../specs/003-compare-scheduling-recovery/quickstart.md)

```sh
.venv/bin/retry-lab compare-brokers --project "$LAB_PROJECT" --scenario scheduling --output "$LAB_EXPORT/scheduling"
.venv/bin/retry-lab report --input evidence/scheduling-broker-comparison/complete
```

After reset, the retained comparison replays with exit 0. Both modes kept one original appointment and the same four allocations in each run. Protected mode returned its original appointment ID. Naïve mode reported ``resource_conflict``. The separate real JetStream checkpoint-omission bundle replays with exit 2 and an unknown final effect. [Complete report](../evidence/scheduling-broker-comparison/complete/report.md) · [Incomplete report](../evidence/scheduling-broker-comparison/incomplete/report.md)

The 2026-12-12 host sample flushed useful progress in 30.8 ms at startup, 27.7 ms for comparison, and 38.1 ms for scoped reset. Readiness, recovery and teardown times are recorded separately. [Qualification](../evidence/scheduling-broker-comparison/qualification.json)

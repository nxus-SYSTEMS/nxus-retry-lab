# Application model launcher

The application launcher is separate from the assistant/model that builds a
project. It is an optional Ochsner adoption recipe, not a new default for generic
PoCs. Generated projects receive the manifest-pinned, standard-library runtime
under `tools/poc-runtime/`; only explicit `--application-preset` selection creates
`poc-launch.json`. Existing applications need reviewed integration and their own
tests before these commands replace their quickstart.

Use Python 3.11+ in the application's prepared environment, from its repository
root. Check the effective configuration before launching:

```sh
python tools/poc-runtime/launch.py --help
python tools/poc-runtime/launch.py --doctor
python tools/poc-runtime/launch.py
python tools/poc-runtime/launch.py --model YOUR_SUPPORTED_MODEL
```

Model selection is explicit CLI choice, then the adapter's existing model
environment variable, then its retained default. MVP requires an explicit choice
when no environment value is set. Unsupported provider/model choices still fail
through the application's normal checks; the launcher never silently switches
models. BOB retains its shared usage/cost ledger and supported-model checks.

For BOB and the four original Ochsner applications, runtime LLM use of the named
Ochsner key is authorized without application spending/call limits until further
notice (Operator policy, 2026-10-13). Normal browser and CLI launch needs no
special allowance flag or midnight renewal. This covers running the application,
including functional qualification, testing, validation and similar execution.
It excludes model work used to create/change application or test code, and does
not expand unrelated media or model-research work. Fake/offline/unit tests remain
zero-live-call and need no vault retrieval merely to execute. It does
not relax credential handling, provider constraints, request/context/output
bounds, timeouts, retries, concurrency or scheduling authority safeguards.

Configure `POC_SECRET_HELPER` with an absolute path to the trusted executable, or
provide `bw-get-secret` on PATH. The Ochsner preset reads exactly
`[Env] (Ochsner PoC) OPENAI_API_KEY`, field `notes`. Its note must contain one raw
scalar value, not a document or `KEY=value` assignment. Retrieve through the
existing secure credential mechanism; never put values in config, shell argv,
tracked files or logs. An item-read failure is not proof of absence: check the
helper's session and local vault synchronization before provisioning anything.
There is no inherited-key or generic-item fallback.

`--help` performs no credential lookup. `--doctor` validates local configuration,
dependencies, ports and BOB's existing accounting storage without retrieving a key,
starting services, reserving usage or making a model request. A successful doctor
is point-in-time readiness, not genuine-model qualification or application
acceptance. Model launch captures the helper output privately and passes the key
only to model-bearing children; the BOB browser viewer remains key-free. This is
process isolation, not an OS sandbox or a promise of Python memory zeroization.

BOB, Lab and Policy support explicit `--offline`; Enhanced and MVP retain their
documented deterministic demos rather than inventing interactive offline mode.
There is no automatic offline downgrade. `--interface cli|browser` is restricted
to interfaces the selected adapter actually supports. Optional `--api-port`,
`--ui-port` and `--transport-port` accept only relevant, unoccupied loopback ports.
BOB browser keeps its existing nested ephemeral synthetic service. BOB CLI
instead directly supervises the unchanged supplied server on loopback port 4010
by default; use `--interface cli --api-port PORT` for an isolated alternate port.
It passes that exact URL to the CLI and stops only its owned server on exit.
An occupied port fails safely rather than borrowing or stopping its listener.
BOB browser does not accept `--api-port`, and CLI does not accept `--transport-port`.

The supervisor owns only the children it starts. It registers each child
immediately, cleans them up on cancellation/startup failure/unexpected exit, and
never kills an unrelated listener to reclaim a port. Service readiness requires
both a loopback connection and bounded `lsof` evidence that the exact owned child
holds that loopback listening socket. Install/provide `lsof` on PATH before
launch; a missing probe fails before credential retrieval. This readiness path is
qualified on macOS ARM; Linux and other platforms remain unqualified. A successful
probe is point-in-time ownership evidence, not authentication of future traffic.
Cancellation reports cleanup uncertainty without exposing private diagnostics.
BOB's existing namespace and shared accounting must not be reset or replaced to
discard history, outstanding reservations or unknown usage. Real storage,
integrity or privacy failures still block unsafe model dispatch. The former
dated allowance is historical; `--unlimited-today` is retired, not required.

## Adoption and verification

Select `ochsner-bob`, `ochsner-enhanced`, `ochsner-lab`, `ochsner-policy` or `ochsner-mvp` with Stage 0's
`--application-preset`. This cannot be combined with the build-agent
`--manifest` option. It does not install optional dependencies, supply application
source, retrieve a key, launch a service or grant spending authority. Complete
native planning and actual constructor/transport, lifecycle, offline and
credential-sentinel tests in the consumer. Keep native `tasks.md` as its only
implementation completion ledger. Preserve the runtime manifest and original
source identity; a copied bundle alone is not a qualified consumer.

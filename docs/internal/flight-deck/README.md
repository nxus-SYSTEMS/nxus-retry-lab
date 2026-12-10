# Project-local Flight Deck and walkthroughs

The scaffold carries a pinned, public-safe Ruby-standard-library Flight Deck,
not access to DevOps or SDK operating state. Ruby and Git are prerequisites.
Stage 0 only copies files/configuration: it runs no app, model, dashboard, vault
helper or network operation. Application runtime and Spec-Kit build auth remain
separate. The dashboard has no credential use or mandated Node dependency.

## Populate native mappings

`project.yaml` is created with this project's bounded technical identity and
six generic elements. Its anticipated `specs/001-<project-id>/` references are
pending, not fabricated native artifacts. After Specify/Tasks, rebind those two
paths to the actual feature and populate approved FR IDs, native task IDs,
capabilities and element mappings. Customize labels to this project's scope.
Keep implementation progress solely in native `tasks.md`; this config maps it,
never duplicates checkboxes. `project.example.yaml` explains the empty shape.

Missing native files make doctor fail safely. Empty mappings are unavailable,
not completion. Checked tasks are not verification or acceptance. Evidence keeps
its original source revision/date/scope and applicable limits; unknown, stale,
dirty or unsupported evidence must not be promoted to green.

```sh
ruby --disable-gems tools/aeos-dashboard/poc-self-check
ruby --disable-gems tools/aeos-dashboard/poc-flight-deck doctor
ruby --disable-gems tools/aeos-dashboard/poc-flight-deck generate
ruby --disable-gems tools/aeos-dashboard/poc-flight-deck latest
```

The first command verifies the actual bundle and an isolated synthetic consumer;
it does not qualify your application. Generation writes six immutable artifacts
only under ignored `tmp/aeos-dashboards/<project-id>/`. `open`, `latest`, `list`
do not regenerate. `clean` requires confirmation and refuses unknown or edited
artifacts. Never use the maintainer-unbundled option to repair a consumer: restore
the exact reviewed distribution instead. Manifest/footer hashes detect edits;
they are not signatures, rights grants or human acceptance.

## Individual walkthrough completion

Use [the portable contract](../../../tools/poc-docs/CONTRACT.md). Build one
catalog-resolved guide per distinct required scenario, with native source IDs,
Step 0 setup, Step 1 launch, numbered synthetic samples, interaction visuals,
exact action/result, recovery, effects/cleanup and known gaps. Group actual
control screenshots by purpose/role/state; preserve clean originals, separate
annotation layers, provenance/dimensions/hashes and human privacy/readability
review. Schematics remain explicitly labeled, never claimed as UI execution.

```sh
python tools/poc-docs/check_walkthroughs.py --root . --catalog docs/user/walkthroughs/catalog.json
```

Use a verified Python 3.11+ interpreter. An absent/empty catalog is pending, not
success. Add project-specific actor/control/scenario coverage tests; the portable
checker does not hard-code domain roles. A structural pass is not workflow,
pixel/privacy, accessibility or production qualification. No model or app is
started by this checker. Keep revision history near the end, before references.

## Distribution provenance

Dashboard: DevOps `ea7cfea9405f593a56b54c782212ccd9539bd178`, CLEAN,
24-file export, mechanism 1.0.0. The bundled manifest binds those exact bytes and
notices. Portable checker/contract: reviewed BOB source
`612d4bff51bc79ba172b03f325420db3f0240bab`; hash pins in the Template's
bootstrap export prevent silent drift. Update distributions deliberately after
review, not by an unpinned runtime download. Neither source is a private runtime
dependency or proof of a generated project's own outcomes.

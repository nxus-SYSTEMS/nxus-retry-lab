# Retry lab shot list and capture instructions

The [voiceover and captions](script.md) run 3:30. Match each shot to its entry in [scene-evidence.json](scene-evidence.json). Use the classification on the lower third from the first frame of each shot.

| Time | Scene | Classification | Screen cue |
| --- | --- | --- | --- |
| 00:00–00:28 | `architecture` | Illustration | Start on [the editable diagram](architecture.svg). Hold the commit and acknowledgment boundary as the reader’s connection appears. |
| 00:28–01:00 | `inventory-checkpoint` | Recorded replay | Show [inventory at the checkpoint](stills/inventory-before.png), then use the [timeline](observed-timeline.md#inventory-a01a02) to show the forced exit and broker redelivery. |
| 01:00–01:36 | `inventory-outcome` | Recorded replay | Compare [inventory after recovery](stills/inventory-after.png) with the checkpoint still. Hold on the two naïve reservation IDs and the single protected ID. Show the recorded ack attempt with broker receipt unknown. |
| 01:36–02:00 | `scheduling-checkpoint` | Recorded replay | Show [scheduling at the checkpoint](stills/scheduling-before.png). Hold on the appointment ID and four synthetic resource allocations. |
| 02:00–02:35 | `scheduling-outcome` | Recorded replay | Show [scheduling after recovery](stills/scheduling-after.png). Highlight `resource_conflict` and `booked · replayed` in their separate columns. |
| 02:35–02:57 | `scheduling-controls` | Recorded replay | Use the [source-bound capacity observations](../evidence/qualification/scheduling-controls-a08.json) and the [retained changed-slot case](../evidence/scheduling/capacity-verification.json). Show the two outcomes and committed appointments or allocations. |
| 02:57–03:30 | `offline-review` | Recorded replay | Show the [clean checkout result](../evidence/qualification/clean-checkout.json) and [incomplete comparison](../evidence/qualification/incomplete/report.md). Hold the missing checkpoint reason and the offline exit code. |

## Capture a live insert

Use the [runbook](../docs/demo-runbook.md#prepare-the-worktree-and-local-images) to check the clean worktree, CPython 3.11, the lock, and both local image digests. Start recording after provisioning in a fresh terminal with a neutral prompt. Frame the command/result area only. Display the captured command name and bounded output or the final report, and label the insert **Live execution**. Bind any substituted shot to that capture’s source revision, run ID and trace observations before editing it into the package.

```sh
export UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never
REVIEW_OUT=$(mktemp -d /tmp/nxus-retry-review.XXXXXXXX)
LAB_PROJECT=$(uv run --locked python -c 'from uuid import uuid4; print("review-" + uuid4().hex)')
uv run --locked retry-lab start --project "$LAB_PROJECT"
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario inventory \
  --output "$REVIEW_OUT/inventory"
uv run --locked retry-lab compare --project "$LAB_PROJECT" --scenario scheduling \
  --output "$REVIEW_OUT/scheduling"
RETRY_LAB_EVIDENCE_DIR="$REVIEW_OUT/incomplete" \
  uv run --locked pytest tests/acceptance/test_rabbitmq_evidence.py -q -k test_incomplete_live_run
uv run --locked retry-lab reset --project "$LAB_PROJECT" --confirm "$LAB_PROJECT"
uv run --locked retry-lab report --input "$REVIEW_OUT/inventory"
uv run --locked retry-lab report --input "$REVIEW_OUT/scheduling"
report_rc=0
uv run --locked retry-lab report --input "$REVIEW_OUT/incomplete" || report_rc=$?
test "$report_rc" -eq 2
```

Begin and end takes on the commands above. Crop the prompt and local paths before use. Inspect the rendered capture for credentials, shell history, non-synthetic data, and private paths. Keep a clean copy of the capture and preserve the raw source evidence with its original revision. For an offline take, use the three `report` commands after reset and label it **Recorded replay**.

## Recreate the four recorded-replay stills

The PNGs are 1440 × 810 views of selected trace fields. The checkpoint stills use the first committed readback, and the recovery stills use the final independent readback. These stills show the complete identifier strings; the short source revision displayed in the footer resolves to the full revision in the manifest. Generate replacements only in a disposable worktree and update the matching capture digests if a reviewed replacement is promoted.

<details>
<summary>Repeatable local capture command for macOS with Google Chrome installed</summary>

Run from the worktree root after the documented interpreter check. The command renders local HTML with a temporary browser profile. It produces the four PNGs under `media/stills` and removes the temporary HTML and profile.

```sh
.venv/bin/python - <<'PRODUCER_CAPTURE'
import html
import json
from pathlib import Path
import subprocess
import tempfile

style = """
* { box-sizing:border-box }
body { margin:0; background:#edf3fa; color:#182638;
       font-family:-apple-system,BlinkMacSystemFont,Helvetica,Arial,sans-serif }
main { padding:62px 72px 45px }
header p { margin:0 0 16px; color:#145c65; font-size:20px;
           font-weight:750; text-transform:uppercase; letter-spacing:2px }
h1 { margin:0; font-size:55px; letter-spacing:-1.6px; line-height:1.1 }
.subtitle { font-size:24px; color:#344860; margin:16px 0 30px }
section { display:grid; grid-template-columns:1fr 1fr; gap:22px }
article { min-height:435px; padding:29px 32px; border:2px solid #ccd9e7;
          border-radius:19px; background:white }
article.protected { border-color:#a8d4cb; background:#f6fcfa }
h2 { font-size:24px; margin:0 0 23px }
h3 { font-size:37px; margin:0 0 24px; letter-spacing:-1px; line-height:1.15 }
.record { font-size:20px; margin:14px 0; line-height:1.42 }
strong { display:block; margin-top:22px; font-size:21px }
code { font-family:Menlo,Consolas,monospace; font-size:18px; color:#243b55 }
footer { margin-top:24px; font-size:19px; color:#344860 }
"""

def card(scenario, mode, phase):
    path = Path("evidence") / scenario / f"{mode}.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    check, = [
        row for row in rows
        if row["event_type"] == "readback_observed" and row["details"]["phase"] == phase
    ]
    assert check["details"]["provenance"] == "independent_postgresql"
    state = check["details"]["state"]
    results = [row["details"] for row in rows if row["event_type"] == "delivery_result"]
    application = results[0 if phase == "at_checkpoint" else 1]
    status = html.escape(application["result"]["status"])
    disposition = html.escape(application["disposition"])
    revision = rows[0]["details"]["source"]["revision"][:7]
    seq = check["seq"]
    if scenario == "inventory":
        count = len(state["reservations"])
        metrics = f"{state['stock']} units · {count} {'reservation' if count == 1 else 'reservations'}"
        id_lines = "<br>".join(
            f"<code>{html.escape(row['reservation_id'])}</code>" for row in state["reservations"]
        )
        records = f"<p class='record'>Reservation IDs<br>{id_lines}</p>"
    else:
        appointment, = state["appointments"]
        allocations = [html.escape(row["resource_id"]) for row in state["allocations"]]
        metrics = f"1 appointment · {len(allocations)} allocations"
        records = (
            f"<p class='record'>Appointment<br><code>{html.escape(appointment['appointment_id'])}</code></p>"
            f"<p class='record'>{html.escape(appointment['slot_start_utc'])}<br>{' · '.join(allocations)}</p>"
        )
    label = "Naïve" if mode == "naive" else "Protected"
    result_label = "First delivery result" if phase == "at_checkpoint" else "Redelivery result"
    return f"""<article class="{mode}">
      <h2>{label}</h2><h3>{metrics}</h3>{records}
      <strong>{result_label}</strong>
      <p class="record"><code>{status} · {disposition}</code></p>
      <p class="record">Readback #{seq} · revision {revision}</p>
    </article>"""

chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
scratch = Path(".superpowers")
scratch.mkdir(exist_ok=True)
output = Path("media/stills").resolve()
output.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(prefix="producer-replay-", dir=scratch) as tmp:
    workspace = Path(tmp).resolve()
    for scenario in ("inventory", "scheduling"):
        for when, phase, title, detail in (
            ("before", "at_checkpoint", "at the checkpoint", "After the first commit and before acknowledgment"),
            ("after", "after_recovery", "after recovery", "After the broker redelivered the original request"),
        ):
            name = f"{scenario}-{when}"
            source = workspace / f"{name}.html"
            source.write_text(f"""<!doctype html><html lang="en"><meta charset="UTF-8">
              <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
              <title>{scenario.title()} {title}</title><style>{style}</style><main>
              <header><p>Recorded replay · Synthetic fixture</p><h1>{scenario.title()} {title}</h1></header>
              <p class="subtitle">{detail}</p><section>
              {card(scenario, "naive", phase)}{card(scenario, "protected", phase)}
              </section><footer>Independent PostgreSQL readbacks · See the scene manifest for full trace references.</footer>
              </main></html>""", encoding="utf-8")
            target = output / f"{name}.png"
            result = subprocess.run(
                [str(chrome), "--headless=new", "--disable-gpu", "--hide-scrollbars",
                 "--disable-background-networking", "--disable-component-update", "--disable-sync",
                 "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND",
                 "--no-first-run", f"--user-data-dir={workspace / 'profile'}",
                 "--force-device-scale-factor=1", "--window-size=1440,810",
                 f"--screenshot={target}", source.as_uri()],
                timeout=30, capture_output=True,
            )
            if result.returncode or not target.is_file():
                raise RuntimeError(f"Headless capture failed for {name} (exit {result.returncode}).")
            print(f"Captured {target.name}")
PRODUCER_CAPTURE
```

</details>

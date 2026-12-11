"""Use local services to witness an actual incomplete comparison for A10."""
import importlib
import json
import os
from pathlib import Path

from retry_lab.runner import run_comparison

ROOT = Path(__file__).resolve().parents[2]


def test_incomplete_live_run(lab, tmp_path, capsys):
    root = Path(os.environ.get("RETRY_LAB_EVIDENCE_DIR", str(tmp_path / "incomplete")))
    index = run_comparison(lab.project, "inventory", root, root=ROOT, _omit_checkpoint=True)
    assert index["status"] == "incomplete"
    assert "protected" not in index["legs"]
    path = root / index["legs"]["naive"]["trace"]["path"]
    events = [json.loads(line) for line in path.read_text().splitlines()]
    kinds = [event["event_type"] for event in events]
    assert "publish_confirmed" in kinds and "worker_exited" in kinds
    assert "checkpoint_observed" not in kinds and "readback_observed" not in kinds
    assert any("checkpoint" in reason.lower() for reason in index["reasons"])
    cli = importlib.import_module("retry_lab.__main__")
    assert cli.main(["report", "--input", str(root)]) == 2

    replay = json.loads(capsys.readouterr().out)
    assert replay["incomplete_phase"] == "checkpoint"
    assert replay["committed_effect"] == "unknown"
    assert any("Timed out awaiting checkpoint_observed." in reason for reason in replay["reasons"])
    assert any("readback" in gap for gap in replay["gaps"])

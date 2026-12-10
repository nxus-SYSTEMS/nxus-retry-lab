"""A10 offline verification must derive outcomes rather than trust summary labels."""
from hashlib import sha256
import importlib
import json
from pathlib import Path
import shutil

import pytest


ROOT = Path(__file__).resolve().parents[1]


def read_report(path):
    return importlib.import_module("retry_lab.trace").read_comparison(path)


def bundle(tmp_path, scenario="inventory"):
    target = tmp_path / scenario
    shutil.copytree(ROOT / "evidence" / scenario, target)
    return target


def rewrite_trace(root, mode, change):
    index_path = root / "comparison.json"
    index = json.loads(index_path.read_bytes())
    leg = index["legs"][mode]
    trace_path = root / leg["trace"]["path"]
    rows = [json.loads(line) for line in trace_path.read_text().splitlines()]
    change(rows)
    for seq, row in enumerate(rows, 1):
        row["seq"] = seq
    trace_path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    leg["trace"]["sha256"] = sha256(trace_path.read_bytes()).hexdigest()
    manifest_path = root / leg["manifest"]["path"]
    manifest = json.loads(manifest_path.read_bytes())
    manifest["trace"] = leg["trace"]
    manifest["readback_refs"] = [
        row["seq"] for row in rows if row["event_type"] == "readback_observed"
    ]
    manifest_path.write_text(json.dumps(manifest))
    leg["manifest"]["sha256"] = sha256(manifest_path.read_bytes()).hexdigest()
    index_path.write_text(json.dumps(index))


def test_offline_replay_derives_verified_result_without_services(tmp_path, monkeypatch):
    import socket

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("network used"))
    report = read_report(bundle(tmp_path))
    assert report["status"] == "verified"
    assert report["view"] == "recorded_replay"


def test_tampered_observation_digest_cannot_pass(tmp_path):
    root = bundle(tmp_path)
    with (root / "protected.jsonl").open("a") as stream:
        stream.write("{}\n")
    assert read_report(root)["status"] == "incomplete"


@pytest.mark.parametrize("remove", ["checkpoint_observed", "worker_exited", "publish_confirmed"])
def test_missing_required_observation_is_incomplete_even_when_hashes_match(tmp_path, remove):
    root = bundle(tmp_path)
    rewrite_trace(root, "protected", lambda rows: rows.__setitem__(slice(None), [
        row for row in rows if row["event_type"] != remove
    ]))
    assert read_report(root)["status"] == "incomplete"


def test_expected_values_cannot_stand_in_for_database_readback(tmp_path):
    root = bundle(tmp_path)

    def edit(rows):
        final = next(row for row in reversed(rows) if row["event_type"] == "readback_observed")
        final["details"]["provenance"] = "expected_fixture"

    rewrite_trace(root, "protected", edit)
    assert read_report(root)["status"] == "incomplete"


def test_partial_booking_allocation_cannot_pass_offline(tmp_path):
    root = bundle(tmp_path, "scheduling")

    def edit(rows):
        final = next(row for row in reversed(rows) if row["event_type"] == "readback_observed")
        final["details"]["state"]["allocations"].pop()

    rewrite_trace(root, "protected", edit)
    assert read_report(root)["status"] == "failed"


def test_client_ack_cannot_be_relabelled_broker_confirmation(tmp_path):
    root = bundle(tmp_path)

    def edit(rows):
        row = next(row for row in rows if row["event_type"] == "ack_attempted")
        row["details"]["broker_receipt"] = "confirmed"

    rewrite_trace(root, "protected", edit)
    assert read_report(root)["status"] == "incomplete"


def test_ignored_missing_checkpoint_fixture_is_incomplete(tmp_path):
    root = bundle(tmp_path)
    (root / "protected.jsonl").write_bytes((ROOT / "tests/fixtures/incomplete-run.jsonl").read_bytes())
    assert read_report(root)["status"] == "incomplete"

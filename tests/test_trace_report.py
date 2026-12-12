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
    if rows and rows[0]["event_type"] == "run_started":
        manifest["started"] = rows[0]["details"]
    if rows and rows[-1]["event_type"] == "run_finished":
        finish = rows[-1]["details"]
        leg.update(status=finish["status"], reason=finish["reason"])
        manifest.update(status=finish["status"], reason=finish["reason"])
    manifest["readback_refs"] = [
        row["seq"] for row in rows if row["event_type"] == "readback_observed"
    ]
    manifest_path.write_text(json.dumps(manifest))
    leg["manifest"]["sha256"] = sha256(manifest_path.read_bytes()).hexdigest()
    index_path.write_text(json.dumps(index))


@pytest.mark.parametrize("scenario", ["inventory", "scheduling"])
def test_offline_replay_derives_verified_result_without_services(tmp_path, monkeypatch, scenario):
    import socket

    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("network used"))
    report = read_report(bundle(tmp_path, scenario))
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


def rewrite_start(root, mode, path, value=None, *, remove=False):
    def edit(rows):
        current = rows[0]["details"]
        for name in path[:-1]:
            current = current[name]
        if remove:
            del current[path[-1]]
        else:
            current[path[-1]] = value

    rewrite_trace(root, mode, edit)


@pytest.mark.parametrize("next_action", ["", " Inspect the retained evidence before retrying."])
def test_incomplete_checkpoint_replay_preserves_witnessed_phase_and_unknown_effect(tmp_path, next_action):
    root = tmp_path / "incomplete"
    shutil.copytree(ROOT / "evidence" / "qualification" / "incomplete", root)
    reason = "Timed out awaiting checkpoint_observed." + next_action
    if next_action:
        rewrite_trace(root, "naive", lambda rows: rows[-1]["details"].update(reason=reason, phase="checkpoint"))
    result = read_report(root)
    assert result["status"] == "incomplete"
    assert result["incomplete_phase"] == "checkpoint"
    assert result["committed_effect"] == "unknown"
    assert result["reasons"][0] == f"naive {reason}"
    assert any("readback" in gap for gap in result["gaps"])
    assert any("protected" in gap for gap in result["gaps"])


def test_incomplete_replay_does_not_repeat_an_unrecognized_recorded_reason(tmp_path):
    root = tmp_path / "incomplete"
    shutil.copytree(ROOT / "evidence" / "qualification" / "incomplete", root)
    arbitrary = "Timed out awaiting checkpoint_observed. Synthetic unsupported note."
    rewrite_trace(root, "naive", lambda rows: rows[-1]["details"].update(reason=arbitrary))
    report = read_report(root)
    assert report["status"] == "incomplete"
    assert report.get("incomplete_phase") is None
    assert arbitrary not in json.dumps(report)


@pytest.mark.parametrize("path", [
    ("invocation",),
    ("source",),
    ("dependencies", "uv_lock_sha256"),
    ("dependencies", "packages", "psycopg"),
    ("images", "postgres", "reference"),
    ("deadlines_seconds", "worker_ready"),
])
def test_missing_required_start_facts_are_rejected_even_when_hashes_match(tmp_path, path):
    root = bundle(tmp_path)
    for mode in ("naive", "protected"):
        rewrite_start(root, mode, path, remove=True)
    assert read_report(root)["status"] == "incomplete"


@pytest.mark.parametrize(("path", "value"), [
    (("invocation", "arguments", "project"), "another-project"),
    (("dependencies", "packages", "psycopg"), "3.3.11"),
    (("dependencies", "uv_lock_sha256"), "a" * 64),
    (("images", "rabbitmq", "image_id"), "sha256:" + "a" * 64),
    (("deadlines_seconds", "publish"), 9),
    (("source", "revision"), "a" * 40),
])
def test_mismatched_start_facts_cannot_qualify_two_valid_legs(tmp_path, path, value):
    root = bundle(tmp_path)
    rewrite_start(root, "protected", path, value)
    assert read_report(root)["status"] == "incomplete"


@pytest.mark.parametrize(("path", "value"), [
    (("invocation", "arguments", "output"), "/synthetic/absolute/path"),
    (("invocation", "arguments", "mode"), "naive"),
    (("deadlines_seconds", "checkpoint"), True),
    (("images", "postgres", "reference"), "postgres:17"),
])
def test_malformed_provenance_is_rejected(tmp_path, path, value):
    root = bundle(tmp_path)
    rewrite_start(root, "protected", path, value)
    assert read_report(root)["status"] == "incomplete"


@pytest.mark.parametrize("state", [
    {"revision": "a" * 40, "working_tree": "dirty"},
    {"revision": None, "working_tree": "unknown"},
])
def test_valid_diagnostic_sources_can_replay_observed_effects(tmp_path, state):
    root = bundle(tmp_path)
    for mode in ("naive", "protected"):
        rewrite_start(root, mode, ("source",), state)
    report = read_report(root)
    assert report["status"] == "verified"
    assert report["source_scope"] == "diagnostic"


@pytest.mark.parametrize("damage", ["remove_redelivery", "wrong_body", "missing_readback_field", "truncated_trace"])
def test_replay_rejects_matching_hashes_with_incomplete_observations(tmp_path, damage):
    root = bundle(tmp_path)

    def edit(rows):
        if damage in {"remove_redelivery", "wrong_body"}:
            replacement = next(row for row in reversed(rows) if row["event_type"] == "delivery_received")
            if damage == "remove_redelivery":
                rows.remove(replacement)
            else:
                replacement["details"]["body_sha256"] = "a" * 64
        elif damage == "missing_readback_field":
            final = next(row for row in reversed(rows) if row["event_type"] == "readback_observed")
            del final["details"]["state"]["stock"]
        else:
            rows.pop()

    rewrite_trace(root, "protected", edit)
    assert read_report(root)["status"] == "incomplete"


def test_leg_verifier_treats_a_different_witnessed_allocation_as_failed(tmp_path):
    from retry_lab.report import verify_complete_leg

    root = bundle(tmp_path, "scheduling")
    manifest = json.loads((root / "protected.manifest.json").read_bytes())
    rows = [json.loads(row) for row in (root / "protected.jsonl").read_bytes().splitlines()]
    expected = json.loads((ROOT / "scenarios" / "scheduling.json").read_bytes())["requests"][0]["payload"]
    event, matches, observed = verify_complete_leg(manifest, rows, expected)
    assert event == {"event_id": "booking-event", "operation_id": "booking-intent"}
    assert matches is True
    _, matches, observed = verify_complete_leg(manifest, rows, {**expected, "equipment_id": "different"})
    assert matches is False
    assert observed == expected


@pytest.mark.parametrize("slot", ["2030-01-15T14:00:00+00:00", "2030-01-15T14:15:00Z"])
def test_replay_uses_canonical_scheduling_slot_validation(tmp_path, slot):
    root = bundle(tmp_path, "scheduling")

    def edit(rows):
        for row in rows:
            if row["event_type"] == "readback_observed":
                state = row["details"]["state"]
                for record in state["appointments"] + state["allocations"]:
                    record["slot_start_utc"] = slot

    rewrite_trace(root, "protected", edit)
    if not slot.endswith("+00:00"):
        rewrite_trace(root, "naive", edit)
    report = read_report(root)
    assert report["status"] == ("verified" if slot.endswith("+00:00") else "incomplete")


def test_live_verifier_validates_before_the_supervisor_writes_its_verdict(tmp_path):
    from retry_lab.report import verify_complete_leg

    root = bundle(tmp_path, "scheduling")
    manifest = json.loads((root / "protected.manifest.json").read_bytes())
    rows = [json.loads(row) for row in (root / "protected.jsonl").read_bytes().splitlines()]
    expected = json.loads((ROOT / "scenarios" / "scheduling.json").read_bytes())["requests"][0]["payload"]
    expected["slot_start_utc"] = "2030-01-15T09:00:00-05:00"
    _, matches, observed = verify_complete_leg(manifest, rows[:-1], expected, live=True)
    assert matches is True
    assert observed["slot_start_utc"] == "2030-01-15T14:00:00Z"
    with pytest.raises(ValueError, match="run_finished"):
        verify_complete_leg(manifest, rows[:-1], expected)
    with pytest.raises(ValueError, match="outcome"):
        verify_complete_leg(manifest, rows, expected, live=True)


@pytest.mark.parametrize("recognized", [True, False])
def test_startup_timeout_replay_does_not_require_a_leg_or_echo_notes(tmp_path, recognized):
    root = bundle(tmp_path)
    path = root / "comparison.json"
    index = json.loads(path.read_bytes())
    timeout = "Local service readiness deadline expired. Check Docker and reset this exact project if needed."
    note = "Synthetic unsupported note."
    index.update(status="incomplete", legs={}, source_scope="diagnostic", incomplete_phase="service_readiness",
                 reasons=[timeout, note] if recognized else [note])
    path.write_text(json.dumps(index))
    report = read_report(root)
    assert report["status"] == "incomplete"
    assert report.get("incomplete_phase") == ("service_readiness" if recognized else None)
    assert note not in json.dumps(report)
    if recognized:
        assert report["reasons"] == [timeout]
        assert len(report["gaps"]) == 2


def test_recorded_sql_timeout_keeps_its_phase_and_next_action(tmp_path):
    root = tmp_path / "incomplete"
    shutil.copytree(ROOT / "evidence/qualification/incomplete", root)
    reason = "Deadline expired during at_checkpoint. Inspect the retained evidence before retrying."
    rewrite_trace(root, "naive", lambda rows: rows[-1]["details"].update(reason=reason, phase="at_checkpoint"))
    report = read_report(root)
    assert report["status"] == "incomplete"
    assert report["incomplete_phase"] == "at_checkpoint"
    assert report["committed_effect"] == "unknown"
    assert any(reason in item for item in report["reasons"])


@pytest.mark.parametrize(("field", "value", "verdict"), [
    ("status", None, "incomplete"),
    ("reservation_id", None, "incomplete"),
    ("reservation_id", "wrong-reservation", "failed"),
])
def test_missing_result_evidence_differs_from_an_observed_wrong_id(tmp_path, field, value, verdict):
    root = bundle(tmp_path)

    def change(rows):
        replay = next(row for row in reversed(rows) if row["event_type"] == "delivery_result")
        result = replay["details"]["result"]
        if value is None:
            result.pop(field)
        else:
            result[field] = value

    rewrite_trace(root, "protected", change)
    assert read_report(root)["status"] == verdict


def test_missing_id_in_independently_read_stored_result_is_incomplete(tmp_path):
    root = bundle(tmp_path)

    def change(rows):
        snapshot = next(row for row in reversed(rows) if row["event_type"] == "readback_observed")
        snapshot["details"]["state"]["results"][0]["result"].pop("reservation_id")

    rewrite_trace(root, "protected", change)
    assert read_report(root)["status"] == "incomplete"


@pytest.mark.parametrize("scenario", ("inventory", "scheduling"))
def test_legacy_replay_keeps_mode_leg_projection_through_dispatch(tmp_path, scenario):
    root = bundle(tmp_path, scenario)
    directory_view = read_report(root)
    assert directory_view == read_report(root / "comparison.json")
    assert directory_view["status"] == "verified" and directory_view["view"] == "recorded_replay"
    assert set(directory_view["legs"]) == {"naive", "protected"}
    assert "slots" not in directory_view


def test_committed_fixture_digest_reads_the_selected_allowlisted_git_blob(monkeypatch, tmp_path):
    from hashlib import sha256
    from retry_lab import trace

    revision = "a" * 40
    data = b'{"scenario": "scheduling"}\n'
    queried = []

    def git(root, *args):
        queried.append((root, args))
        return data

    monkeypatch.setattr(trace, "_git_output", git)
    assert trace.committed_fixture_digest(tmp_path, revision, "scheduling") == sha256(data).hexdigest()
    assert queried == [(tmp_path, ("cat-file", "blob", f"{revision}:scenarios/scheduling.json"))]
    assert trace.committed_fixture_digest(tmp_path, revision, "../outside") is None
    assert len(queried) == 1


def test_committed_scheduling_blob_must_exist_at_the_recorded_revision(monkeypatch, tmp_path):
    from hashlib import sha256
    from subprocess import CalledProcessError
    from retry_lab import trace

    revision = "a" * 40
    checkout_data = b"fixture in checkout"
    (tmp_path / "scenarios").mkdir()
    (tmp_path / "scenarios/scheduling.json").write_bytes(checkout_data)
    monkeypatch.setattr(trace, "_git_output", lambda *_: b"different committed bytes")
    assert trace.committed_fixture_digest(tmp_path, revision, "scheduling") != sha256(checkout_data).hexdigest()

    def missing(*_args):
        raise CalledProcessError(1, "git")

    monkeypatch.setattr(trace, "_git_output", missing)
    assert trace.committed_fixture_digest(tmp_path, revision, "scheduling") is None


@pytest.mark.parametrize(("relative", "scenario", "status", "version"), (
    ("scheduling", "scheduling", "verified", 1),
    ("inventory", "inventory", "verified", 1),
    ("broker-comparison/phase-9/complete", "inventory", "verified", 2),
    ("broker-comparison/phase-9/incomplete", "inventory", "incomplete", 2),
))
def test_retained_archives_replay_without_services_or_optional_client(monkeypatch, relative, scenario, status, version):
    import socket
    import sys

    def no_network(*_args, **_kwargs):
        pytest.fail("Offline evidence attempted a network connection")

    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setitem(sys.modules, "nats", None)
    directory = ROOT / "evidence" / relative
    index = directory / "comparison.json"
    before = {path: sha256(path.read_bytes()).hexdigest() for path in directory.rglob("*") if path.is_file()}
    direct = read_report(index)
    assert read_report(directory) == direct
    assert (direct["scenario"], direct["status"], direct["view"]) == (scenario, status, "recorded_replay")
    assert json.loads(index.read_bytes())["schema_version"] == version
    assert all(sha256(path.read_bytes()).hexdigest() == digest for path, digest in before.items())

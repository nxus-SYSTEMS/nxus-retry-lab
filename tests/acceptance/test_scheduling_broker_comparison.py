"""Qualify the same scheduling booking across both owned local brokers."""

from uuid import uuid4

from retry_lab.contracts import ProtectionMode, RunSpec, RunStatus
from retry_lab.report import verify_broker_trial
from retry_lab.runner import _observe_run

from conftest import ROOT


def _observed(rows, event):
    return [row["details"] for row in rows if row["event_type"] == event]


def _assert_booking_trial(rows, mode):
    initial, checkpoint, recovered = _observed(rows, "readback_observed")
    assert [item["phase"] for item in (initial, checkpoint, recovered)] == [
        "initial", "at_checkpoint", "after_recovery"
    ]
    assert all(item["provenance"] == "independent_postgresql" for item in (initial, checkpoint, recovered))
    assert all(value == [] for value in initial["state"].values())
    [appointment] = checkpoint["state"]["appointments"]
    assert recovered["state"]["appointments"] == [appointment]
    assert recovered["state"]["allocations"] == checkpoint["state"]["allocations"]
    assert appointment["slot_start_utc"] == "2030-01-15T14:00:00Z"
    assert {row["resource_kind"]: row["resource_id"] for row in recovered["state"]["allocations"]} == {
        "patient": "patient-1", "provider": "provider-1", "room": "room-1", "equipment": "equipment-1",
    }
    assert len(recovered["state"]["allocations"]) == 4
    assert all(row["appointment_id"] == appointment["appointment_id"] for row in recovered["state"]["allocations"])
    result = _observed(rows, "delivery_result")[-1]
    expected = ({"status": "booked", "appointment_id": appointment["appointment_id"]}
                if mode is ProtectionMode.PROTECTED else {"status": "resource_conflict"})
    assert result["result"] == expected
    [attempt] = _observed(rows, "ack_attempted")
    assert attempt["worker_id"] == result["worker_id"]
    [published] = _observed(rows, "publish_confirmed")
    first, replay = _observed(rows, "delivery_received")
    assert first["event_id"] == replay["event_id"] == published["event_id"]
    assert first["operation_id"] == replay["operation_id"] == published["operation_id"]
    assert first["body_sha256"] == replay["body_sha256"]


def test_scheduling_protected_pair_preserves_each_original_booking(comparison_lab):
    comparison_id = uuid4().hex
    destinations = set()
    for broker in ("rabbitmq", "jetstream"):
        spec = RunSpec(comparison_lab.project, uuid4().hex, "scheduling", ProtectionMode.PROTECTED,
                       transport=broker, comparison_id=comparison_id)
        run = _observe_run(spec, ROOT, comparison_lab, broker_comparison=True)
        assert run.status == RunStatus.VERIFIED, (broker, run.reason)
        manifest = {"schema_version": 2, "comparison_id": comparison_id, "run_id": spec.run_id,
                    "scenario": spec.scenario, "broker": broker, "mode": spec.mode.value,
                    "destination": spec.broker_destination, "started": run.observations[0]["details"],
                    "readback_refs": list(run.readback_refs), "status": run.status.value, "reason": run.reason}
        checked = verify_broker_trial(manifest, run.observations)
        assert checked["status"] == "verified", checked["gaps"]
        _assert_booking_trial(run.observations, spec.mode)
        assert spec.destination not in destinations
        destinations.add(spec.destination)


def test_scheduling_public_four_trial_comparison_and_scoped_reset(tmp_path):
    import json
    import subprocess
    import sys

    from retry_lab.comparison_evidence import SLOTS, load_broker_index, load_broker_trial
    from conftest import owned_lab_project
    from test_broker_comparison import _bundle_bytes, _cli, _offline_report, _project_resources

    output = tmp_path / "complete"
    with owned_lab_project() as (_, separate), owned_lab_project() as (_, target):
        profile = "broker-comparison"
        unrelated = _project_resources(separate.project, profile)
        assert unrelated
        command = [
            sys.executable, "-m", "retry_lab", "compare-brokers", "--project", target.project,
            "--scenario", "scheduling", "--output", str(output),
        ]
        result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=4 * 215 + 60)
        assert result.returncode == 0, result.stderr + result.stdout
        index = load_broker_index(output)
        assert json.loads(result.stdout) == index and index["status"] == "verified"
        assert index["scenario"] == "scheduling"
        destinations, run_ids = set(), set()
        for broker, mode in SLOTS:
            manifest, rows = load_broker_trial(output, index, broker, mode)
            assert manifest["status"] == "verified"
            _assert_booking_trial(rows, ProtectionMode(mode))
            first, replacement = _observed(rows, "delivery_received")
            if broker == "rabbitmq":
                assert [first["native"]["redelivered"], replacement["native"]["redelivered"]] == [False, True]
            else:
                assert [first["native"]["delivery_count"], replacement["native"]["delivery_count"]] == [1, 2]
                for key in ("stream", "consumer", "stream_sequence"):
                    assert first["native"][key] == replacement["native"][key]
            run_ids.add(manifest["run_id"])
            destinations.add(tuple(sorted(manifest["destination"].items())))
        assert len(run_ids) == len(destinations) == 4
        retained = _bundle_bytes(output)
        wrong = _cli("reset", "--project", target.project, "--confirm", target.project, cwd=tmp_path)
        assert wrong.returncode == 1 and _project_resources(target.project, profile)
        assert _cli("reset", "--project", target.project, "--confirm", separate.project).returncode == 1
        result = _cli("reset", "--project", target.project, "--confirm", target.project)
        assert result.returncode == 0, result.stderr
        assert not _project_resources(target.project, profile)
        assert _project_resources(separate.project, profile) == unrelated

    replay = _offline_report(output)
    assert replay.returncode == 0, replay.stdout + replay.stderr
    summary = json.loads(replay.stdout)
    assert (summary["view"], summary["status"], summary["scenario"]) == ("recorded_replay", "verified", "scheduling")
    assert _bundle_bytes(output) == retained


def test_missing_jetstream_scheduling_checkpoint(tmp_path):
    import json
    import os
    from pathlib import Path

    from retry_lab.comparison_evidence import SLOTS, load_broker_trial
    from retry_lab.runner import _capture_incomplete_scheduling
    from conftest import owned_lab_project
    from test_broker_comparison import _bundle_bytes, _offline_report, _project_resources

    requested = os.environ.get("RETRY_LAB_SCHEDULING_EVIDENCE_DIR")
    output = Path(requested) if requested else tmp_path / "incomplete"
    with owned_lab_project() as (_, lab):
        index = _capture_incomplete_scheduling(lab.project, output, root=ROOT)
        assert index["scenario"] == "scheduling" and index["status"] == "incomplete"
        if requested:
            assert index["source_scope"] == "committed"
        target = ("jetstream", "protected")
        for broker, mode in SLOTS - {target}:
            unstarted = index["slots"][broker][mode]
            assert unstarted["status"] == "unstarted" and "only protected JetStream" in unstarted["reason"]
            assert all(unstarted[key] is None for key in ("run_id", "destination", "manifest", "trace"))
        manifest, rows = load_broker_trial(output, index, *target)
        assert manifest["status"] == "incomplete"
        assert "checkpoint" in manifest["reason"]
        [first] = _observed(rows, "delivery_received")
        assert first["native"]["delivery_count"] == 1
        assert _observed(rows, "commit_observed")[0]["boundary"] == "outer_transaction"
        assert not _observed(rows, "checkpoint_observed")
        assert [row["phase"] for row in _observed(rows, "readback_observed")] == ["initial"]
        assert len(_project_resources(lab.project, "broker-comparison")) == 7
        retained = _bundle_bytes(output)

    assert not _project_resources(lab.project, "broker-comparison")
    result = _offline_report(output)
    assert result.returncode == 2, result.stdout + result.stderr
    replay = json.loads(result.stdout)
    assert replay["view"] == "recorded_replay" and replay["incomplete_phase"] == "checkpoint"
    slot = replay["slots"]["jetstream"]["protected"]
    assert slot["committed_effect"] == "unknown" and any("checkpoint" in gap for gap in slot["gaps"])
    assert slot["proof"]["publication"] and len(slot["proof"]["deliveries"]) == 1
    assert slot["proof"]["checkpoint"] is None and slot["proof"]["acknowledgment"] is None
    assert _bundle_bytes(output) == retained

"""Reproduce the inventory crash against two owned brokers and inspect its evidence."""

from contextlib import suppress
import json
import os
from pathlib import Path
from selectors import DefaultSelector, EVENT_READ
import signal
import subprocess
import sys
from time import monotonic
from uuid import uuid4

from retry_lab.comparison_evidence import SLOTS, load_broker_index, load_broker_trial, write_broker_comparison
from retry_lab.contracts import ProtectionMode, RunReport, RunSpec, RunStatus

from retry_lab.environment import LabEnvironment, _Deadline, _scan
from retry_lab.trace import create_output, validate_output

from conftest import ROOT, owned_lab_project


def test_protected_pair_retains_the_original_committed_result(comparison_lab):
    from retry_lab.runner import _observe_run

    comparison_id = uuid4().hex
    run_ids = set()
    for broker in ("rabbitmq", "jetstream"):
        spec = RunSpec(comparison_lab.project, uuid4().hex, "inventory", ProtectionMode.PROTECTED,
                       transport=broker, comparison_id=comparison_id)
        report = _observe_run(spec, ROOT, comparison_lab, broker_comparison=True)
        assert report.status is RunStatus.VERIFIED, (broker, report.reason)
        assert spec.run_id not in run_ids
        run_ids.add(spec.run_id)
        _check_trial(spec, report)


def test_full_cli_comparison_retains_four_independently_verified_trials(cli_comparison_project, tmp_path):
    output = tmp_path / "complete"
    command = [sys.executable, "-m", "retry_lab", "compare-brokers",
               "--project", cli_comparison_project, "--output", str(output)]
    started = monotonic()
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, start_new_session=True) as process:
        try:
            with DefaultSelector() as selector:
                selector.register(process.stderr, EVENT_READ)
                progress = process.stderr.readline() if selector.select(timeout=15) else ""
            feedback_ms = (monotonic() - started) * 1000
            still_running = process.poll() is None
            stdout, stderr = process.communicate(timeout=4 * (150 + 60 + 5) + 60)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise
    assert process.returncode == 0, progress + stderr
    assert still_running and "compar" in progress.lower(), progress
    print(f"compare-brokers first useful stderr: {feedback_ms:.1f} ms")

    result = json.loads(stdout)
    index = load_broker_index(output)
    assert index == result
    assert index["schema_version"] == 2 and index["scenario"] == "inventory"
    assert index["status"] == "verified"
    assert set(index["slots"]) == {"rabbitmq", "jetstream"}

    run_ids, scopes = set(), set()
    effects = {}
    for broker, slots in index["slots"].items():
        assert set(slots) == {"naive", "protected"}
        effects[broker] = {}
        for mode, slot in slots.items():
            assert slot["status"] == "verified", (broker, mode, slot)
            assert slot["manifest"]["path"] == f"trials/{broker}/{mode}.manifest.json"
            assert slot["trace"]["path"] == f"trials/{broker}/{mode}.jsonl"
            manifest, rows = load_broker_trial(output, index, broker, mode)
            spec = RunSpec(cli_comparison_project, slot["run_id"], "inventory", ProtectionMode(mode),
                           transport=broker, comparison_id=index["comparison_id"])
            assert slot["destination"] == spec.broker_destination
            assert spec.run_id not in run_ids
            run_ids.add(spec.run_id)
            scopes.add(tuple(sorted(slot["destination"].items())))
            report = RunReport(spec, RunStatus.VERIFIED, tuple(rows), tuple(manifest["readback_refs"]))
            effects[broker][mode] = _check_trial(spec, report)
    assert len(run_ids) == len(scopes) == 4
    assert effects["rabbitmq"] == effects["jetstream"] == {"naive": (9, 8, 2), "protected": (9, 9, 1)}

    retained = _bundle_bytes(output)
    project_ids = _project_resources(cli_comparison_project, "broker-comparison")
    assert len(project_ids) == 7  # Three services, three volumes, one network.
    with owned_lab_project(profile="lab") as (_, peer):
        peer_ids = _project_resources(peer.project, "lab")
        assert len(peer_ids) == 5
        unowned_checkout = tmp_path / "unowned-checkout"
        unowned_checkout.mkdir()
        denied = _cli("reset", "--project", peer.project, "--confirm", peer.project, cwd=unowned_checkout)
        assert denied.returncode == 1 and "ownership" in denied.stderr.lower(), denied.stderr
        assert _project_resources(peer.project, "lab") == peer_ids
        assert _project_resources(cli_comparison_project, "broker-comparison") == project_ids

        reset = _cli("reset", "--project", cli_comparison_project, "--confirm", cli_comparison_project)
        assert reset.returncode == 0, reset.stderr
        assert json.loads(reset.stdout) == {"status": "removed", "project": cli_comparison_project}
        assert not _project_resources(cli_comparison_project, "broker-comparison")
        assert _project_resources(peer.project, "lab") == peer_ids
        assert _bundle_bytes(output) == retained
    assert not _project_resources(peer.project, "lab")

    offline = _offline_report(output)
    assert offline.returncode == 0, offline.stdout + offline.stderr
    result = json.loads(offline.stdout)
    assert result["status"] == "verified" and result["view"] == "recorded_replay"
    assert result["comparison_id"] == index["comparison_id"]
    for broker, slots in result["slots"].items():
        assert set(slots) == {"naive", "protected"}
        for slot in slots.values():
            assert slot["status"] == "verified", (broker, slot)
    assert set(result["slots"]) == set(index["slots"])
    assert _bundle_bytes(output) == retained


def test_missing_jetstream_checkpoint(tmp_path):
    from retry_lab.runner import _observe_run

    requested = Path(os.environ.get("RETRY_LAB_COMPARISON_EVIDENCE_DIR", str(tmp_path / "incomplete")))
    destination = validate_output(requested, ROOT)
    slot_key = ("jetstream", "protected")
    unstarted = {key: "The checkpoint-loss exercise runs only protected JetStream." for key in SLOTS if key != slot_key}
    comparison_id = uuid4().hex
    with owned_lab_project() as (environment, endpoints):
        spec = RunSpec(endpoints.project, uuid4().hex, "inventory", ProtectionMode.PROTECTED,
                       transport="jetstream", comparison_id=comparison_id)
        with environment.comparison(endpoints.project) as session:
            output = create_output(destination, ROOT)
            report = _observe_run(spec, ROOT, session.ready(), omit_checkpoint=True, broker_comparison=True)
            assert report.status is RunStatus.INCOMPLETE
            assert "Timed out awaiting checkpoint_observed." in report.reason
            started = report.observations[0]["details"]
            index = write_broker_comparison(output, comparison_id, [report], fixture_sha256=started["fixture_sha256"],
                                            source=started["source"], unstarted=unstarted)
        assert len(_project_resources(endpoints.project, "broker-comparison")) == 7
        retained = _bundle_bytes(output)

    assert not _project_resources(endpoints.project, "broker-comparison")
    assert _bundle_bytes(output) == retained
    assert load_broker_index(output) == index
    assert index["status"] == "incomplete"
    for broker, mode in unstarted:
        slot = index["slots"][broker][mode]
        assert slot["status"] == "unstarted" and slot["reason"] == unstarted[(broker, mode)]
        assert all(slot[key] is None for key in ("run_id", "destination", "manifest", "trace"))
    manifest, rows = load_broker_trial(output, index, *slot_key)
    assert manifest["status"] == "incomplete" and manifest["run_id"] == spec.run_id
    assert [row["event_type"] for row in rows] == [
        "run_started", "readback_observed", "publish_attempted", "publish_confirmed", "worker_ready",
        "delivery_received", "commit_observed", "delivery_result", "worker_exited", "run_finished",
    ]
    [readback] = [row for row in rows if row["event_type"] == "readback_observed"]
    assert readback["details"]["phase"] == "initial"
    assert readback["details"]["provenance"] == "independent_postgresql"
    assert readback["details"]["state"]["stock"] == 10
    assert manifest["readback_refs"] == [readback["seq"]]
    first, committed, finished = [row["details"] for row in rows if row["event_type"] in
                                   {"delivery_received", "commit_observed", "worker_exited"}]
    assert first["native"]["delivery_count"] == 1
    assert committed["boundary"] == "outer_transaction"
    assert first["worker_id"] == committed["worker_id"] == finished["worker_id"]
    assert finished["forced"] is True and finished["exit_code"] == -signal.SIGKILL

    offline = _offline_report(output)
    assert offline.returncode == 2, offline.stdout + offline.stderr
    replay = json.loads(offline.stdout)
    assert replay["status"] == "incomplete" and replay["view"] == "recorded_replay"
    assert replay["comparison_id"] == comparison_id
    protected = replay["slots"]["jetstream"]["protected"]
    assert protected["status"] == "incomplete" and protected["committed_effect"] == "unknown"
    assert any("checkpoint" in gap.lower() for gap in protected["gaps"])
    assert protected["proof"]["checkpoint"] is None and protected["proof"]["acknowledgment"] is None
    for broker, mode in unstarted:
        assert replay["slots"][broker][mode]["status"] == "unstarted"
    assert _bundle_bytes(output) == retained


def _bundle_bytes(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def _project_resources(project, profile):
    environment = LabEnvironment(ROOT)
    with environment._operation(project, _Deadline("acceptance resource inspection", 15)) as docker:
        return {(resource.kind, resource.name, resource.key) for resource in _scan(docker, project, profile)}


def _cli(*arguments, cwd=ROOT):
    return subprocess.run([sys.executable, "-m", "retry_lab", *arguments], cwd=cwd,
                          capture_output=True, text=True, timeout=30)


def _offline_report(output):
    # This interpreter cannot import the optional client and the tested project has been removed.
    return subprocess.run([
        sys.executable, "-c",
        "import sys; sys.modules['nats'] = None; from retry_lab.__main__ import main; "
        "raise SystemExit(main(sys.argv[1:]))", "report", "--input", str(output),
    ], cwd=ROOT, capture_output=True, text=True, timeout=30)


def _check_trial(spec, report):
    def events(kind):
        return [row for row in report.observations if row["event_type"] == kind]

    assert all(row["schema_version"] == 2 and row["broker"] == spec.transport
               and row["mode"] == spec.mode.value and row["run_id"] == spec.run_id
               and row["comparison_id"] == spec.comparison_id for row in report.observations)
    [initial, at_checkpoint, recovered] = events("readback_observed")
    expected_phases = ("initial", "at_checkpoint", "after_recovery")
    assert tuple(row["details"]["phase"] for row in (initial, at_checkpoint, recovered)) == expected_phases
    assert all(row["details"]["provenance"] == "independent_postgresql"
               and row["details"]["namespace"] == spec.run_id
               for row in (initial, at_checkpoint, recovered))
    assert list(report.readback_refs) == [initial["seq"], at_checkpoint["seq"], recovered["seq"]]

    [attempt] = events("publish_attempted")
    [accepted] = events("publish_confirmed")
    [first, replacement] = events("delivery_received")
    [first_commit, replay_commit] = events("commit_observed")
    [checkpoint] = events("checkpoint_observed")
    [forced, clean_exit] = events("worker_exited")
    [original_result, replay_result] = events("delivery_result")
    [ack] = events("ack_attempted")
    [first_ready, replacement_ready] = events("worker_ready")

    order = (initial, attempt, accepted, first, first_commit, original_result, checkpoint, at_checkpoint,
             forced, replacement_ready, replacement, replay_commit, replay_result, ack, recovered, clean_exit)
    assert all(earlier["seq"] < later["seq"] for earlier, later in zip(order, order[1:]))
    assert first_ready["seq"] < first["seq"]
    assert checkpoint["details"]["name"] == "postcommit-preack"
    assert first_commit["details"]["boundary"] == replay_commit["details"]["boundary"] == "outer_transaction"
    assert forced["details"]["forced"] is True and forced["details"]["exit_code"] == -signal.SIGKILL
    assert clean_exit["details"]["forced"] is False and clean_exit["details"]["exit_code"] == 0

    first_info, next_info = first["details"], replacement["details"]
    first_worker, next_worker = first_info["worker_id"], next_info["worker_id"]
    assert first_worker != next_worker
    assert first_worker == first_ready["details"]["worker_id"] == forced["details"]["worker_id"]
    assert next_worker == replacement_ready["details"]["worker_id"] == clean_exit["details"]["worker_id"]
    assert next_worker == ack["details"]["worker_id"]
    for identity in ("event_id", "operation_id"):
        assert first_info[identity] == next_info[identity] == attempt["details"][identity] == accepted["details"][identity]
    assert first_info["body_sha256"] == next_info["body_sha256"]
    assert len(first_info["body_sha256"]) == 64
    first_native, next_native = first_info["native"], next_info["native"]
    [ack_receipt] = events("ack_receipt")
    assert ack["seq"] < ack_receipt["seq"] < recovered["seq"]
    for key in ("worker_id", "event_id", "operation_id"):
        assert ack_receipt["details"][key] == ack["details"][key]
    receipt_status = ack_receipt["details"]["broker_receipt"]
    publication = accepted["details"]["native"]
    assert ack["details"].get("broker_receipt", "unknown") == "unknown"
    if spec.transport == "rabbitmq":
        assert publication["routed"] is True
        assert not first_native["redelivered"] and next_native["redelivered"]
        assert receipt_status == "unknown"
    else:
        assert (first_native["delivery_count"], next_native["delivery_count"]) == (1, 2)
        assert next_native["consumer_sequence"] > first_native["consumer_sequence"]
        for identity in ("stream", "consumer"):
            assert first_native[identity] == next_native[identity] == spec.broker_destination[identity]
        assert first_native["stream_sequence"] == next_native["stream_sequence"] == publication["stream_sequence"] > 0
        assert publication["stream"] == spec.broker_destination["stream"]
        assert publication.get("duplicate", False) is False
        assert receipt_status in ("unknown", "confirmed")

    before, parked, after = (row["details"]["state"] for row in (initial, at_checkpoint, recovered))
    assert before["item_id"] == "stock" and before["stock"] == 10
    assert all(before[key] == [] for key in ("reservations", "receipts", "results", "conflicts"))
    assert parked["stock"] == 9
    [reservation] = parked["reservations"]
    original_id = reservation["reservation_id"]
    assert reservation in after["reservations"]
    assert all({key: row[key] for key in ("item_id", "quantity", "operation_id")} == {
        "item_id": "stock", "quantity": 1, "operation_id": first_info["operation_id"],
    } for row in after["reservations"])
    assert after["conflicts"] == parked["conflicts"] == []
    assert original_result["details"]["disposition"] == "applied"
    original = {"status": "reserved", "reservation_id": original_id}
    assert original_result["details"]["result"] == original

    if spec.mode == ProtectionMode.PROTECTED:
        assert after["stock"] == 9 and after["reservations"] == parked["reservations"]
        [receipt] = parked["receipts"]
        [result] = parked["results"]
        assert receipt["event_id"] == first_info["event_id"]
        assert receipt["operation_id"] == result["operation_id"] == first_info["operation_id"]
        assert after["receipts"] == parked["receipts"] and after["results"] == parked["results"]
        assert replay_result["details"]["disposition"] == "replayed"
        assert replay_result["details"]["result"] == result["result"] == original
    else:
        assert after["stock"] == 8 and len(after["reservations"]) == 2
        [additional_id] = [row["reservation_id"] for row in after["reservations"]
                           if row["reservation_id"] != original_id]
        assert all(state[key] == [] for state in (parked, after) for key in ("receipts", "results"))
        assert replay_result["details"]["disposition"] == "applied"
        assert replay_result["details"]["result"] == {"status": "reserved", "reservation_id": additional_id}
    return parked["stock"], after["stock"], len(after["reservations"])

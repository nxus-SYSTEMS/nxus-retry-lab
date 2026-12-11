"""Regressions for evidence provenance and incomplete bundles."""
import subprocess

from retry_lab.contracts import ProtectionMode, RunReport, RunSpec, RunStatus
from retry_lab.trace import Trace, source_identity, write_comparison


def make_report(mode, *, status=RunStatus.VERIFIED, digest="a" * 64):
    spec = RunSpec("test", mode.value, "inventory", mode, comparison_id="comparison")
    trace = Trace(spec)
    trace.append("run_started", {
        "source": {"revision": "a" * 40, "working_tree": "clean"},
        "fixture_sha256": digest, "fault": spec.fault, "namespace": spec.run_id,
    })
    return RunReport(spec, status, tuple(trace.events), reason="Mismatch" if status == RunStatus.FAILED else None)


def test_observation_does_not_change_after_it_is_captured():
    trace = Trace(make_report(ProtectionMode.NAIVE).spec)
    details = {"state": {"stock": 9}}
    trace.append("readback_observed", details)
    details["state"]["stock"] = 8
    assert trace.events[0]["details"]["state"]["stock"] == 9


def test_ambient_git_variables_cannot_change_source_identity(tmp_path, monkeypatch):
    repository = tmp_path / "source"
    repository.mkdir()
    subprocess.run(["git", "init", "-q", str(repository)], check=True, capture_output=True)
    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "--allow-empty", "-qm", "fixture"], cwd=repository,
                    check=True, capture_output=True)
    expected = source_identity(repository)
    assert expected["working_tree"] == "clean"
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "not-the-repository"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path))
    assert source_identity(repository) == expected


def test_comparison_cannot_pass_with_mismatched_fixtures(tmp_path):
    reports = [make_report(ProtectionMode.NAIVE), make_report(ProtectionMode.PROTECTED, digest="b" * 64)]
    result = write_comparison(tmp_path, "inventory", "comparison", reports)
    assert result["status"] == "incomplete"
    assert any("fixture" in reason.lower() for reason in result["reasons"])


def test_absent_leg_is_incomplete_even_if_retained_leg_failed(tmp_path):
    result = write_comparison(tmp_path, "inventory", "comparison",
                              [make_report(ProtectionMode.NAIVE, status=RunStatus.FAILED)])
    assert result["status"] == "incomplete"
    assert any("protected" in reason for reason in result["reasons"])

def test_worker_exit_record_does_not_claim_kill_if_already_exited():
    from unittest.mock import Mock
    from retry_lab.contracts import ProtectionMode, RunSpec
    from retry_lab.runner import Worker
    from retry_lab.trace import Trace

    worker = Worker.__new__(Worker)
    worker.worker_id = "exited-worker"
    worker.closed = False
    worker._process = Mock(exitcode=0)
    worker._process.is_alive.return_value = False
    worker._reader = Mock()
    trace = Trace(RunSpec("test", "proof", "inventory", ProtectionMode.NAIVE))
    worker.finish(trace, force=True, wait=1)
    worker._process.kill.assert_not_called()
    assert trace.events[0]["details"]["forced"] is False

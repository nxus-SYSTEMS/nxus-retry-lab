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
    assert result["status"] == "failed"
    assert any("fixture" in reason.lower() for reason in result["reasons"])


def test_absent_leg_is_incomplete_even_if_retained_leg_failed(tmp_path):
    result = write_comparison(tmp_path, "inventory", "comparison",
                              [make_report(ProtectionMode.NAIVE, status=RunStatus.FAILED)])
    assert result["status"] == "incomplete"
    assert any("protected" in reason for reason in result["reasons"])

"""Test the command's public error and progress contract."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def invoke(*arguments):
    return subprocess.run(
        [sys.executable, "-B", "-m", "retry_lab", *arguments],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True, text=True, timeout=20,
    )


@pytest.mark.parametrize("command", ("start", "run", "compare", "reset"))
def test_supported_commands_offer_specific_help(command):
    response = invoke(command, "--help")
    assert response.returncode == 0
    assert "--project" in response.stdout


def test_invalid_scenario_uses_validation_exit_status(tmp_path):
    destination = tmp_path / "proof"
    response = invoke("compare", "--project", "fake", "--scenario", "unavailable",
                      "--output", str(destination))
    assert response.returncode == 1
    assert "scenario" in response.stderr.lower()
    assert not destination.exists()


def test_reset_requires_matching_confirmation_before_service_access():
    response = invoke("reset", "--project", "owned-lab", "--confirm", "another-lab")
    assert response.returncode == 1
    assert "confirm" in response.stderr.lower()


@pytest.mark.parametrize(("command", "extra", "phase"), (
    ("start", ("--profile", "broker-comparison"), "readiness"),
    ("reset", ("--confirm", "proof"), "ownership"),
))
def test_local_progress_precedes_service_dependency_loading(command, extra, phase):
    stop_at_service_import = """
import builtins
import runpy
import sys

original_import = builtins.__import__

def instrumented_import(name, *args, **kwargs):
    if name in ("aio_pika", "psycopg"):
        print("loading service dependencies", file=sys.stderr, flush=True)
        raise SystemExit(0)
    return original_import(name, *args, **kwargs)

builtins.__import__ = instrumented_import
runpy.run_module("retry_lab", run_name="__main__")
"""
    response = subprocess.run(
        [sys.executable, "-B", "-c", stop_at_service_import, command, "--project", "proof", *extra],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True, text=True, timeout=20,
    )
    assert response.returncode == 0
    assert response.stdout == ""
    first, second = response.stderr.splitlines()
    assert phase in first and "proof" in first
    assert second == "loading service dependencies"


@pytest.mark.parametrize(("command", "extra"), (("start", ()), ("reset", ("--confirm", "proof\nunsafe"))))
def test_invalid_local_project_is_never_included_in_progress(command, extra):
    response = invoke(command, "--project", "proof\nunsafe", *extra)
    assert response.returncode == 1
    assert "project slug" in response.stderr
    assert "unsafe" not in response.stderr
    assert response.stdout == ""


def test_compare_refuses_existing_output_before_service_access(tmp_path):
    destination = tmp_path / "proof"
    destination.mkdir()
    marker = destination / "trace.txt"
    marker.write_text("existing")
    response = invoke("compare", "--project", "not-started", "--scenario", "inventory",
                      "--output", str(destination))
    assert response.returncode == 1
    assert "output" in response.stderr.lower()
    assert marker.read_text() == "existing"

def test_successful_start_returns_structured_status(monkeypatch, capsys):
    import json
    from retry_lab import __main__ as cli
    from retry_lab import environment
    from retry_lab.environment import LabEndpoints

    class OwnLab:
        def __init__(self, root):
            pass

        def start(self, project):
            return LabEndpoints(project, 56729, 54329, "private-broker", "private-database", {})

    monkeypatch.setattr(environment, "LabEnvironment", OwnLab)
    assert cli.main(["start", "--project", "proof"]) == 0
    stdout = capsys.readouterr().out
    result = json.loads(stdout)
    assert result["status"] == "ready" and result["project"] == "proof"
    assert "127.0.0.1:56729" in result["summary"]
    assert "private-broker" not in stdout and "private-database" not in stdout


def test_readiness_timeout_exports_an_offline_comparison(tmp_path, monkeypatch, capsys):
    import json
    from retry_lab import __main__ as cli
    from retry_lab import runner
    from retry_lab.environment import EnvironmentTimeout

    def unavailable(self, project):
        observed = capsys.readouterr()
        assert "Comparing two runs" in observed.err
        raise EnvironmentTimeout(
            "Local service readiness deadline expired. Check Docker and reset this exact project if needed."
        )

    monkeypatch.setattr(runner.LabEnvironment, "get", unavailable)
    out = tmp_path / "comparison"
    args = ["compare", "--project", "owned-lab", "--scenario", "inventory", "--output", str(out)]
    assert cli.main(args) == 2
    observed = json.loads(capsys.readouterr().out)
    assert observed["status"] == "incomplete" and not observed["legs"]
    assert observed["incomplete_phase"] == "service_readiness"
    assert (out / "comparison.json").is_file() and (out / "report.md").is_file()
    assert cli.main(["report", "--input", str(out)]) == 2
    replay = json.loads(capsys.readouterr().out)
    assert replay["incomplete_phase"] == "service_readiness"
    assert any("service readiness deadline" in reason for reason in replay["reasons"])


def test_ownership_failure_still_exits_one(tmp_path, monkeypatch, capsys):
    from retry_lab import __main__ as cli
    from retry_lab import runner
    from retry_lab.environment import EnvironmentError

    def not_owned(self, project):
        raise EnvironmentError("Project ownership could not be confirmed.")

    monkeypatch.setattr(runner.LabEnvironment, "get", not_owned)
    out = tmp_path / "comparison"
    args = ["compare", "--project", "foreign", "--scenario", "inventory", "--output", str(out)]
    assert cli.main(args) == 1
    assert "ownership" in capsys.readouterr().err
    assert not (out / "comparison.json").exists()


@pytest.mark.parametrize("command", ["run", "compare"])
def test_first_progress_is_flushed_before_a_timeout(tmp_path, monkeypatch, capsys, command):
    import sys
    from retry_lab import __main__ as cli, runner
    from retry_lab.environment import EnvironmentTimeout

    progress = []
    original = sys.stderr

    class Stderr:
        def write(self, text):
            original.write(text)

        def flush(self):
            progress.append("flushed")
            original.flush()

    def waits(*args, **kwargs):
        assert progress == ["flushed"]
        raise EnvironmentTimeout("Local service readiness deadline expired.")

    entry = "run_to_output" if command == "run" else "run_comparison"
    monkeypatch.setattr(runner, entry, waits)
    args = [command, "--project", "owned-lab", "--scenario", "inventory",
            "--output", str(tmp_path / "fresh")]
    if command == "run":
        args += ["--mode", "protected"]
    with monkeypatch.context() as context:
        context.setattr(sys, "stderr", Stderr())
        assert cli.main(args) == 2
    assert "deadline expired" in capsys.readouterr().err


def test_standalone_readiness_timeout_preserves_incomplete_run(tmp_path, monkeypatch, capsys):
    import json
    from retry_lab import __main__ as cli
    from retry_lab import runner
    from retry_lab.environment import EnvironmentTimeout

    def unavailable(self, project):
        raise EnvironmentTimeout(
            "Local service readiness deadline expired. Check Docker and reset this exact project if needed."
        )

    monkeypatch.setattr(runner.LabEnvironment, "get", unavailable)
    out = tmp_path / "standalone"
    args = ["run", "--project", "owned-lab", "--scenario", "inventory", "--mode", "protected",
            "--output", str(out)]
    assert cli.main(args) == 2
    observed = json.loads(capsys.readouterr().out)
    assert observed["status"] == "incomplete"
    assert observed["incomplete_phase"] == "service_readiness"
    trace, = (out / "protected.jsonl").read_text().splitlines()
    assert json.loads(trace)["details"]["phase"] == "service_readiness"
    manifest = json.loads((out / "protected.manifest.json").read_text())
    assert manifest["started"] == {} and not manifest["readback_refs"]

def test_compare_brokers_lists_scenarios_and_refuses_in_checkout_output():
    help_result = invoke("compare-brokers", "--help")
    assert help_result.returncode == 0 and "--project" in help_result.stdout
    assert "--scenario {inventory,scheduling}" in help_result.stdout
    output = ROOT / "prohibited-comparison-output"
    result = invoke("compare-brokers", "--project", "not-started", "--output", str(output))
    assert result.returncode == 1 and "outside the checkout" in result.stderr
    assert not output.exists()


def test_comparison_profile_is_selected_explicitly(monkeypatch, capsys):
    import json
    from retry_lab import __main__ as cli
    from retry_lab.environment import LabEndpoints, LabEnvironment

    def start(self, project, *, profile):
        assert profile == "broker-comparison"
        return LabEndpoints(project, 45672, 45432, "private-broker", "private-database", {},
                            nats_port=44222, profile=profile, nats_url="private-nats")

    monkeypatch.setattr(LabEnvironment, "start", start)
    assert cli.main(["start", "--project", "proof", "--profile", "broker-comparison"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["profile"] == "broker-comparison"
    assert "127.0.0.1:44222" in captured.out and "private-nats" not in captured.out


def test_owned_but_unready_comparison_preserves_four_unstarted_slots(monkeypatch, tmp_path, capsys):
    import json
    from contextlib import contextmanager
    from retry_lab import __main__ as cli, runner
    from retry_lab.environment import EnvironmentTimeout

    class Unready:
        def ready(self):
            observed = capsys.readouterr()
            assert "Comparing RabbitMQ and JetStream" in observed.err
            assert not observed.out
            raise EnvironmentTimeout("Local service readiness deadline expired. Inspect the owned project.")

    @contextmanager
    def comparison(self, project):
        assert project == "proof"
        yield Unready()

    monkeypatch.setattr(runner.LabEnvironment, "comparison", comparison)
    out = tmp_path / "comparison"
    assert cli.main(["compare-brokers", "--project", "proof", "--output", str(out)]) == 2
    live = json.loads(capsys.readouterr().out)
    assert live["status"] == "incomplete"
    assert set(live["slots"]) == {"rabbitmq", "jetstream"}
    for slots in live["slots"].values():
        assert set(slots) == {"naive", "protected"}
        assert all(row["status"] == "unstarted" and "readiness" in row["reason"] for row in slots.values())
    assert (out / "comparison.json").is_file()


def test_wrong_profile_is_refused_without_claiming_an_export(monkeypatch, tmp_path, capsys):
    from contextlib import contextmanager
    from retry_lab import __main__ as cli, runner
    from retry_lab.environment import EnvironmentError

    @contextmanager
    def comparison(self, project):
        raise EnvironmentError("Start this owned project with the broker-comparison profile.")
        yield

    monkeypatch.setattr(runner.LabEnvironment, "comparison", comparison)
    out = tmp_path / "comparison"
    assert cli.main(["compare-brokers", "--project", "proof", "--output", str(out)]) == 1
    assert "broker-comparison profile" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize(("status", "exit_code"), [("verified", 0), ("failed", 1), ("incomplete", 2)])
def test_compare_brokers_preserves_stdout_and_verdict_status(monkeypatch, tmp_path, capsys, status, exit_code):
    import json
    import sys
    from retry_lab import __main__ as cli, runner

    flushed = []
    stderr = sys.stderr

    class RecordingStderr:
        def write(self, message):
            return stderr.write(message)

        def flush(self):
            flushed.append(True)
            stderr.flush()

    def compare(*args, **kwargs):
        assert flushed == [True]
        return {"status": status}

    monkeypatch.setattr(runner, "run_broker_comparison", compare)
    with monkeypatch.context() as context:
        context.setattr(sys, "stderr", RecordingStderr())
        assert cli.main(["compare-brokers", "--project", "proof", "--output", str(tmp_path / "out")]) == exit_code
    output = capsys.readouterr()
    assert json.loads(output.out) == {"status": status}
    assert "Comparing RabbitMQ and JetStream" in output.err

@pytest.mark.parametrize("loses_ownership", [False, True])
def test_comparison_continues_only_while_its_owned_scope_is_usable(monkeypatch, tmp_path, loses_ownership):
    from contextlib import contextmanager
    from types import SimpleNamespace

    from retry_lab import runner
    from retry_lab.contracts import RunStatus
    from retry_lab.environment import EnvironmentError

    tried = []
    seen_readiness = []

    class Session:
        def ready(self):
            seen_readiness.append(True)
            if loses_ownership and len(seen_readiness) > 1:
                raise EnvironmentError("Owned resources changed between trials.")
            return self

    @contextmanager
    def comparison(self, project):
        yield Session()

    def observe(spec, root, lab, **options):
        tried.append((spec.transport, spec.mode.value))
        return SimpleNamespace(status=RunStatus.INCOMPLETE if len(tried) == 1 else RunStatus.VERIFIED)

    def write(root, comparison_id, reports, *, fixture_sha256, source, unstarted, source_after, check_source):
        assert len(reports) == len(tried)
        return unstarted

    monkeypatch.setattr(runner.LabEnvironment, "comparison", comparison)
    monkeypatch.setattr(runner, "_observe_run", observe)
    monkeypatch.setattr(runner, "write_broker_comparison", write, raising=False)
    unstarted = runner.run_broker_comparison("proof", tmp_path / "export", root=ROOT)
    assert len(seen_readiness) == 2
    expected = {("rabbitmq", "naive"), ("rabbitmq", "protected"),
                ("jetstream", "naive"), ("jetstream", "protected")}
    assert set(tried).isdisjoint(unstarted) and set(tried) | set(unstarted) == expected
    assert tried[0] == ("rabbitmq", "naive")
    assert len(unstarted) == (3 if loses_ownership else 0)


@pytest.mark.parametrize("scenario", ("inventory", "scheduling"))
@pytest.mark.parametrize(("drift_slot", "final_only"), ((2, False), (4, False), (4, True)))
def test_comparison_detects_source_drift_before_export(monkeypatch, tmp_path, drift_slot, final_only, scenario):
    from contextlib import contextmanager
    from hashlib import sha256
    from retry_lab import runner
    from retry_lab.contracts import RunReport, RunStatus

    initial = {"revision": "1" * 40, "working_tree": "clean"}
    changed = {"revision": "2" * 40, "working_tree": "dirty"}
    tried = []
    reads_after_last = 0

    def source_identity(_):
        nonlocal reads_after_last
        if len(tried) < drift_slot:
            return initial
        if final_only:
            reads_after_last += 1
            if reads_after_last == 1:
                return initial
        return changed

    @contextmanager
    def comparison(self, project):
        class Session:
            def ready(self):
                return self
        yield Session()

    def observe(spec, root, lab, **options):
        tried.append(spec)
        return RunReport(spec, RunStatus.VERIFIED, (
            {"event_type": "run_started", "details": {"source": options["comparison_source"]}},
            {"event_type": "run_finished", "details": {"status": "verified", "reason": None}},
        ))

    def write(root, comparison_id, reports, *, fixture_sha256, source, unstarted, source_after, check_source, scenario='inventory'):
        return reports, unstarted

    digest = sha256((ROOT / f"scenarios/{scenario}.json").read_bytes()).hexdigest()
    monkeypatch.setattr(runner, "source_identity", source_identity)
    monkeypatch.setattr(runner, "committed_inventory_fixture_digest", lambda *_: digest)
    monkeypatch.setattr("retry_lab.trace.committed_fixture_digest", lambda *_: digest)
    monkeypatch.setattr(runner.LabEnvironment, "comparison", comparison)
    monkeypatch.setattr(runner, "_observe_run", observe)
    monkeypatch.setattr(runner, "write_broker_comparison", write)
    selector = {"scenario": scenario} if scenario == "scheduling" else {}
    reports, unstarted = runner.run_broker_comparison("proof", tmp_path / "capture", root=ROOT, **selector)
    assert all(trial.spec.scenario == scenario for trial in reports)
    assert len(reports) == drift_slot and len(unstarted) == 4 - drift_slot
    assert all(trial.status is RunStatus.VERIFIED for trial in reports[:-1])
    affected = reports[-1]
    assert affected.status is RunStatus.INCOMPLETE
    assert affected.observations[0]["details"]["source"] == initial
    finish = affected.observations[-1]["details"]
    assert finish["phase"] == "source_identity" and finish["source_after"] == changed
    assert not unstarted or all("checkout" in reason for reason in unstarted.values())


@pytest.mark.parametrize(("selector", "scenario", "verdict", "code"), (
    ((), "inventory", "verified", 0),
    (("--scenario", "inventory"), "inventory", "verified", 0),
    (("--scenario", "scheduling"), "scheduling", "verified", 0),
    (("--scenario", "scheduling"), "scheduling", "failed", 1),
    (("--scenario", "scheduling"), "scheduling", "incomplete", 2),
))
def test_broker_comparison_selects_scenario(monkeypatch, capsys, tmp_path, selector, scenario, verdict, code):
    import json
    from retry_lab import __main__ as cli, runner

    def compare(project, output, *, root, progress, scenario="inventory"):
        return {"project": project, "scenario": scenario, "status": verdict}

    monkeypatch.setattr(runner, "run_broker_comparison", compare)
    assert cli.main(["compare-brokers", "--project", "proof", "--output", str(tmp_path / "out"), *selector]) == code
    stdout, stderr = capsys.readouterr()
    assert json.loads(stdout) == {"project": "proof", "scenario": scenario, "status": verdict}
    assert "RabbitMQ" in stderr and "JetStream" in stderr


@pytest.mark.parametrize("in_checkout", (True, False))
def test_scheduling_comparison_validates_output_before_acquiring_resources(monkeypatch, tmp_path, in_checkout):
    from retry_lab import __main__ as cli, runner

    root = tmp_path / "checkout"
    root.mkdir()
    monkeypatch.chdir(root)

    def unexpected(*_args):
        pytest.fail("Invalid output reached project acquisition")

    monkeypatch.setattr(runner, "LabEnvironment", unexpected)
    output = root / "proof" if in_checkout else tmp_path / "absent" / "proof"
    assert cli.main(["compare-brokers", "--project", "proof", "--scenario", "scheduling",
                     "--output", str(output)]) == 1
    assert not output.exists()


def test_unsupported_broker_comparison_scenario_is_refused(tmp_path):
    output = tmp_path / "proof"
    response = invoke("compare-brokers", "--project", "proof", "--scenario", "unavailable", "--output", str(output))
    assert response.returncode == 1 and "scenario" in response.stderr and not response.stdout
    assert not output.exists()


@pytest.mark.parametrize("committed", (None, "a" * 64))
def test_scheduling_fixture_provenance_refusal_keeps_four_diagnostic_slots(monkeypatch, tmp_path, committed):
    from contextlib import contextmanager
    import json
    from retry_lab import runner

    @contextmanager
    def comparison(self, project):
        class Owned:
            def ready(self):
                pytest.fail("An unverified fixture reached readiness")
        yield Owned()

    stamp = {"revision": "e" * 40, "working_tree": "clean"}
    monkeypatch.setattr(runner, "source_identity", lambda _root: stamp)
    monkeypatch.setattr("retry_lab.trace.committed_fixture_digest", lambda *_: committed)
    monkeypatch.setattr(runner.LabEnvironment, "comparison", comparison)
    output = tmp_path / "diagnostic"
    emitted = runner.run_broker_comparison("proof", output, root=ROOT, scenario="scheduling")
    assert emitted["source_scope"] == "diagnostic"
    assert emitted["scenario"] == "scheduling" and emitted["status"] == "incomplete"
    all_slots = [slot for modes in emitted["slots"].values() for slot in modes.values()]
    assert len(all_slots) == 4 and all(slot["status"] == "unstarted" for slot in all_slots)
    assert all("scheduling fixture" in slot["reason"] for slot in all_slots)
    result = invoke("report", "--input", str(output))
    assert result.returncode == 2
    replay = json.loads(result.stdout)
    assert replay["source_scope"] == "diagnostic"
    assert replay["incomplete_phase"] == "source_identity"

"""Regression tests for validation, live verdicts, and supervisor deadlines."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from retry_lab import runner
from retry_lab.contracts import ContractError, ProtectionMode, PublishStatus, RunSpec
from retry_lab.trace import write_comparison


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("mode", list(ProtectionMode))
@pytest.mark.parametrize(("scenario", "field", "bad_value"), [
    ("inventory", "quantity", 0),
    ("inventory", "quantity", 1.25),
    ("scheduling", "slot_start_utc", "2030-01-15T14:00:00"),
    ("scheduling", "slot_start_utc", "2030-01-15T14:01:00Z"),
])
def test_invalid_fixture_is_rejected_before_the_lab_is_touched(tmp_path, monkeypatch,
                                                               mode, scenario, field, bad_value):
    fixture = json.loads((ROOT / "scenarios" / f"{scenario}.json").read_text())
    fixture["requests"][0]["payload"][field] = bad_value
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(fixture))

    def unexpected_environment(*args):
        pytest.fail("invalid fixture reached the lab")

    monkeypatch.setattr(runner, "LabEnvironment", unexpected_environment)
    spec = RunSpec("proof", "run-1", scenario, mode, fixture=path)
    with pytest.raises(ContractError, match="fixture"):
        runner.run_scenario(spec, root=ROOT)


@pytest.fixture()
def supervised(monkeypatch):
    """Replay observations from the project's independent, retained inventory proof."""
    rows = [json.loads(line) for line in (ROOT / "evidence/inventory/protected.jsonl").read_text().splitlines()]
    manifest = json.loads((ROOT / "evidence/inventory/protected.manifest.json").read_text())
    started = manifest["started"]
    spec = RunSpec("proof", manifest["run_id"], "inventory", ProtectionMode.PROTECTED,
                   comparison_id=manifest["comparison_id"])
    lab = SimpleNamespace(db_dsn="local", images=started["images"])
    data = SimpleNamespace(now=100.0, reads=[], cleanup=[], initialization=None, initialize_timeout=False,
                           read_timeout=False, delays={})
    monkeypatch.setattr(runner, "monotonic", lambda: data.now)
    monkeypatch.setattr(runner, "source_identity", lambda _: started["source"])
    monkeypatch.setattr(runner, "dependency_identity", lambda _: started["dependencies"])

    class Store:
        def __init__(self, dsn):
            pass

        def initialize(self, run_id, scenario, seed, **kwargs):
            data.initialization = kwargs
            if data.initialize_timeout:
                raise TimeoutError("SQL wait expired")

        def readback(self, run_id, scenario, **kwargs):
            data.reads.append(kwargs)
            if data.read_timeout:
                raise TimeoutError("SQL wait expired")
            snapshots = [r["details"]["state"] for r in rows if r["event_type"] == "readback_observed"]
            return deepcopy(snapshots[len(data.reads) - 1])

    class Worker:
        def __init__(self, lab, spec, queue, worker_id, **kwargs):
            self.worker_id = worker_id
            self.closed = False

        def expect(self, trace, kind, wait, *, record=True):
            delay = data.delays.get((self.worker_id, kind), 0)
            data.now += min(delay, wait)
            if delay > wait:
                raise runner.IncompleteRun(f"Timed out awaiting {kind}. Inspect the retained evidence before retrying.")
            row = next(r["details"] for r in rows
                       if r["details"].get("worker_id") == self.worker_id and r["event_type"] == kind)
            if record:
                trace.append(kind, row)
            return row

        def finish(self, trace, *, force, wait):
            row = next(r["details"] for r in rows
                       if r["details"].get("worker_id") == self.worker_id and r["event_type"] == "worker_exited")
            data.cleanup.append((self.worker_id, force, wait))
            trace.append("worker_exited", row)
            self.closed = True
            return row["forced"]

    async def publish(*args):
        return SimpleNamespace(status=PublishStatus.CONFIRMED)

    monkeypatch.setattr(runner, "Store", Store)
    monkeypatch.setattr(runner, "Worker", Worker)
    monkeypatch.setattr(runner, "_publish", publish)
    return spec, lab, rows, data


def test_store_operations_get_absolute_deadlines_capped_by_remaining_run_time(supervised, monkeypatch):
    spec, lab, _, data = supervised
    monkeypatch.setattr(runner, "_RUN_LIMIT", 3)
    report = runner._observe_run(spec, ROOT, lab)
    assert report.status == "verified", report.reason
    assert data.initialization == {"mode": spec.mode, "deadline": 103.0}
    assert data.reads == [{"deadline": 103.0}, {"deadline": 103.0}]


@pytest.mark.parametrize(("flag", "phase"), [("initialize_timeout", "initialize"), ("read_timeout", "at_checkpoint")])
def test_database_timeout_records_the_phase_and_next_action(supervised, flag, phase):
    spec, lab, _, data = supervised
    setattr(data, flag, True)
    report = runner._observe_run(spec, ROOT, lab)
    assert report.status == "incomplete"
    assert report.observations[-1]["details"]["phase"] == phase
    assert "deadline" in report.reason.lower() and "inspect" in report.reason.lower()
    if phase == "at_checkpoint":
        assert data.cleanup[-1] == ("worker-1", True, 5)


def test_live_result_must_reference_the_observed_reservation(supervised):
    spec, lab, rows, _ = supervised
    for row in rows:
        if row["event_type"] == "delivery_result":
            row["details"]["result"]["reservation_id"] = "different-reservation"
        if row["event_type"] == "readback_observed":
            row["details"]["state"]["results"][0]["result"]["reservation_id"] = "different-reservation"
    report = runner._observe_run(spec, ROOT, lab)
    assert report.status == "failed"


def test_nonzero_replacement_exit_is_incomplete_even_after_readback(supervised):
    spec, lab, rows, _ = supervised
    recovered = next(row for row in rows if row["event_type"] == "worker_exited"
                     and row["details"]["worker_id"] == "worker-2")
    recovered["details"]["exit_code"] = 1
    report = runner._observe_run(spec, ROOT, lab)
    assert report.status == "incomplete"


def test_pair_mismatch_does_not_claim_an_observed_contradiction(tmp_path):
    from retry_lab.contracts import RunReport, RunStatus

    reports = []
    for mode in ProtectionMode:
        run_id = f"run-{mode.value}"
        spec = RunSpec("proof", run_id, "inventory", mode, comparison_id="pair")
        observed = {"event_type": "run_started", "details": {"namespace": run_id, "fixture_sha256": sha256(run_id.encode()).hexdigest(),
                                "fault": "postcommit-preack"}}
        reports.append(RunReport(spec, RunStatus.VERIFIED, (observed,)))
    result = write_comparison(tmp_path, "inventory", "pair", reports)
    assert result["status"] == "incomplete"
    assert any("do not match" in reason for reason in result["reasons"])


def test_commit_result_and_checkpoint_share_the_named_checkpoint_deadline(supervised):
    spec, lab, _, data = supervised
    data.delays.update({("worker-1", "commit_observed"): 10, ("worker-1", "delivery_result"): 6})
    report = runner._observe_run(spec, ROOT, lab)
    assert report.status == "incomplete"
    assert report.observations[-1]["details"]["phase"] == "checkpoint_observed"
    assert "deadline" in report.reason or "Timed out" in report.reason
    assert not report.readback_refs

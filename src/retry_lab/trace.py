"""Capture observations and assemble a local, source-linked evidence bundle."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
import json
import os
import re
from pathlib import Path
import platform
import subprocess
from time import monotonic

from .comparison_evidence import BROKERS, write_broker_comparison as write_broker_comparison
from .contracts import RunReport, RunSpec
from .report import read_comparison as read_comparison


def validate_output(requested: Path, root: Path) -> Path:
    """Resolve a fresh output candidate outside the checkout without creating it."""
    directory = requested.expanduser().absolute()
    if directory.exists() or directory.is_symlink():
        raise ValueError("output directory already exists")
    try:
        parent = directory.parent.resolve(strict=True)
    except FileNotFoundError:
        raise ValueError("output parent must exist") from None
    target = parent / directory.name
    if not parent.is_dir() or target.is_relative_to(root.resolve()):
        raise ValueError("output must be a new directory outside the checkout")
    return target


def create_output(requested: Path, root: Path) -> Path:
    """Claim a new output outside the checkout without overwriting existing evidence."""
    target = validate_output(requested, root)
    try:
        target.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError("output directory already exists") from None
    return target


_GIT_REVISION = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _git_output(root: Path, *args: str) -> bytes:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1",
               GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    return subprocess.run(
        ["git", *args], cwd=root, env=env, capture_output=True, timeout=5, check=True,
    ).stdout


def source_identity(root: Path) -> dict:
    try:
        checkout = Path(os.fsdecode(_git_output(root, "rev-parse", "--show-toplevel").rstrip(b"\n")))
        revision = _git_output(root, "rev-parse", "--verify", "HEAD").strip().decode("ascii", "replace")
        if checkout.resolve() != root.resolve() or not _GIT_REVISION.fullmatch(revision):
            return {"revision": None, "working_tree": "unknown"}
        changes = _git_output(root, "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none")
    except (OSError, subprocess.SubprocessError):
        return {"revision": None, "working_tree": "unknown"}
    return {"revision": revision, "working_tree": "dirty" if changes else "clean"}


def committed_fixture_digest(root: Path, revision: str, scenario: str) -> str | None:
    """Hash an allowlisted fixture blob at the exact revision without reading the working tree."""
    if scenario not in ("inventory", "scheduling") or not _GIT_REVISION.fullmatch(revision):
        return None
    try:
        committed = _git_output(root, "cat-file", "blob", f"{revision}:scenarios/{scenario}.json")
    except (OSError, subprocess.SubprocessError):
        return None
    return sha256(committed).hexdigest()


def committed_inventory_fixture_digest(root: Path, revision: str) -> str | None:
    """Keep inventory callers on the original fixture contract."""
    return committed_fixture_digest(root, revision, "inventory")


def dependency_identity(root: Path, *, broker: str | None = None) -> dict:
    lock = root / "uv.lock"
    packages = ("aio-pika", "aiormq", "psycopg")
    if broker == "jetstream":
        packages += ("nats-py",)
    return {
        "python": platform.python_version(),
        "interpreter": platform.python_implementation(),
        "platform": platform.system(),
        "architecture": platform.machine(),
        "packages": {name: version(name) for name in packages},
        "uv_lock_sha256": sha256(lock.read_bytes()).hexdigest() if lock.is_file() else None,
    }


class Trace:
    """The supervisor is the only writer of the run's causal sequence."""

    def __init__(self, spec: RunSpec, *, version: int = 1) -> None:
        if type(version) is not int or version not in (1, 2):
            raise ValueError("unsupported observation version")
        if version == 2 and spec.transport not in BROKERS:
            raise ValueError("unknown broker for v2 observations")
        self.spec = spec
        self.version = version
        self.started = monotonic()
        self.events: list[dict] = []

    def append(self, event_type: str, details: dict) -> None:
        row = {
            "schema_version": self.version,
            "comparison_id": self.spec.comparison_id,
            "run_id": self.spec.run_id,
            "scenario": self.spec.scenario,
            "mode": self.spec.mode.value,
            "seq": len(self.events) + 1,
            "observed_at_utc": datetime.now(UTC).isoformat(),
            "elapsed_ms": round((monotonic() - self.started) * 1000),
            "event_type": event_type,
            "details": json.loads(json.dumps(details, allow_nan=False)),
        }
        if self.version == 2:
            row["broker"] = self.spec.transport
        self.events.append(row)


def _json_bytes(data: dict) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def _artifact(root: Path, name: str, data: bytes) -> dict:
    path = root / name
    with path.open("xb") as stream:
        stream.write(data)
    return {"path": name, "sha256": sha256(data).hexdigest()}


def write_run(root: Path, report: RunReport) -> dict:
    mode = report.spec.mode.value
    trace_data = b"".join(
        (json.dumps(row, sort_keys=True, allow_nan=False) + "\n").encode()
        for row in report.observations
    )
    trace_ref = _artifact(root, f"{mode}.jsonl", trace_data)
    observations = report.observations
    started = observations[0]["details"] if observations and observations[0]["event_type"] == "run_started" else {}
    info = {
        "schema_version": 1,
        "scenario": report.spec.scenario,
        "comparison_id": report.spec.comparison_id,
        "run_id": report.spec.run_id,
        "mode": mode,
        "status": report.status.value,
        "reason": report.reason,
        "trace": trace_ref,
        "readback_refs": report.readback_refs,
        "started": started,
    }
    finish = observations[-1] if observations and observations[-1]["event_type"] == "run_finished" else {}
    phase = finish.get("details", {}).get("phase")
    if phase:
        info["incomplete_phase"] = phase
    manifest = _artifact(root, f"{mode}.manifest.json", _json_bytes(info))
    result = {"status": info["status"], "reason": report.reason, "manifest": manifest, "trace": trace_ref}
    if phase:
        result["incomplete_phase"] = phase
    return result


def write_comparison(
    root: Path, scenario: str, comparison_id: str, reports: list[RunReport], *,
    incomplete_phase: str | None = None, initial_reason: str | None = None,
) -> dict:
    legs = {report.spec.mode.value: write_run(root, report) for report in reports}
    statuses = {report.status.value for report in reports}
    missing = sorted({"naive", "protected"} - legs.keys())
    reasons = [initial_reason] if initial_reason else []
    reasons.extend(report.reason for report in reports if report.reason)
    starts = [report.observations[0]["details"] if report.observations else {} for report in reports]
    run_ids = {report.spec.run_id for report in reports}
    paired = (
        len(reports) == len(legs) == len(run_ids) == 2
        and all(report.spec.scenario == scenario and report.spec.comparison_id == comparison_id
                for report in reports)
        and all(row.get("namespace") == report.spec.run_id
                for row, report in zip(starts, reports))
        and all(starts[0].get(key) and starts[0].get(key) == starts[1].get(key)
                for key in ("fixture_sha256", "fault", "source", "dependencies", "images", "deadlines_seconds"))
    )
    if missing or "incomplete" in statuses:
        status = "incomplete"
    elif not paired:
        status = "incomplete"
        reasons.append("Comparison identities, fixture or required execution context do not match.")
    else:
        status = "failed" if "failed" in statuses else "verified"
    if missing:
        reasons.append("Absent comparison legs: " + ", ".join(missing) + ".")
    diagnostic = not starts or any(row.get("source", {}).get("working_tree") != "clean" for row in starts)
    lines = ["# Retry lab comparison", "", f"Scenario: {scenario}", f"Run status: {status}", ""]
    if incomplete_phase:
        lines.extend((f"Incomplete phase: {incomplete_phase}", ""))
    if scenario == "inventory":
        lines.extend(("Expected from fixture: stock 8 and two naïve reservations, "
                      "stock 9 and one protected reservation with the original ID.", ""))
    if scenario == "scheduling":
        lines.extend(("Expected from fixture: one appointment and four allocations in each mode. "
                      "The naive replay reports resource_conflict. The protected replay returns "
                      "the original appointment.", ""))
    if diagnostic:
        lines.extend(("Source attribution is diagnostic because a run used an unclean or unknown checkout.", ""))
    lines.extend(reason + "\n" for reason in reasons)
    for report in reports:
        lines.extend((f"## {report.spec.mode.value}", "", f"Status: {report.status.value}", ""))
        leg = legs[report.spec.mode.value]
        lines.append(f"[Trace]({leg['trace']['path']}) · [Manifest]({leg['manifest']['path']})")
        for row in report.observations:
            if row["event_type"] != "readback_observed":
                continue
            details = row["details"]
            state = details["state"]
            if "stock" in state:
                summary = f"stock {state['stock']}, {len(state['reservations'])} reservations"
            else:
                summary = f"{len(state['appointments'])} appointments, {len(state['allocations'])} allocations"
            lines.append(f"- Independent {details['phase']} readback (observation {row['seq']}): {summary}.")
        lines.append("")
    report_ref = _artifact(root, "report.md", ("\n".join(lines) + "\n").encode("utf-8"))
    index = {
        "schema_version": 1, "scenario": scenario, "comparison_id": comparison_id,
        "status": status, "reasons": reasons, "legs": legs, "report": report_ref,
        "source_scope": "diagnostic" if diagnostic else "committed",
    }
    if incomplete_phase:
        index["incomplete_phase"] = incomplete_phase
    _artifact(root, "comparison.json", _json_bytes(index))
    return index

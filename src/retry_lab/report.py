"""Recompute a comparison using only its recorded, digest-linked observations."""

from datetime import datetime, timedelta
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import re
import stat

from .contracts import Envelope


_MODES = ("naive", "protected")
_STATUSES = ("verified", "failed", "incomplete")
_HASH = re.compile(r"[a-f0-9]{64}")
_REVISION = re.compile(r"[a-f0-9]{40}|[a-f0-9]{64}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_VERSION = re.compile(r"[0-9][0-9A-Za-z.!+_-]{0,79}")
_IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")
_IMAGE_PLATFORM = re.compile(r"[a-z0-9]+/[a-z0-9_]+")
_DEADLINES = {"run", "publish", "worker_ready", "checkpoint", "redelivery", "worker_exit"}
_EXTRA_DEADLINES = {"initialize", "sql", "cleanup"}
_CHECKPOINT_TIMEOUT = "Timed out awaiting checkpoint_observed."
_INSPECT_FIRST = "Inspect the retained evidence before retrying."
_CHECKPOINT_REASONS = (_CHECKPOINT_TIMEOUT, f"{_CHECKPOINT_TIMEOUT} {_INSPECT_FIRST}")
_DEADLINE_PHASES = {
    "initialize", "publish", "worker_ready", "delivery_received", "commit_observed",
    "delivery_result", "checkpoint_observed", "at_checkpoint", "after_exit_before_restart",
    "worker_exit", "redelivery", "ack_attempted", "after_recovery", "verification",
}
_READINESS_TIMEOUT = "Local service readiness deadline expired. Check Docker and reset this exact project if needed."
_SCENARIOS = {
    "inventory": ("reserve_inventory", "reservation_id", "reserved"),
    "scheduling": ("book_appointment", "appointment_id", "booked"),
}
_REQUIRED_EVENTS = (
    ("run_started", 1),
    ("publish_attempted", 1),
    ("publish_confirmed", 1),
    ("worker_ready", 2),
    ("delivery_received", 2),
    ("commit_observed", 2),
    ("delivery_result", 2),
    ("checkpoint_observed", 1),
    ("readback_observed", 2),
    ("worker_exited", 2),
    ("ack_attempted", 1),
    ("run_finished", 1),
)


class _InvalidEvidence(ValueError):
    pass


def _require(condition, message: str) -> None:
    if not condition:
        raise _InvalidEvidence(message)


def _matches(pattern: re.Pattern, value) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "A JSON object has duplicate fields.")
    return result


def _invalid_number(_):
    raise _InvalidEvidence("An observation contains a non-finite JSON number.")


def _object(raw: bytes) -> dict:
    try:
        data = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid_number)
    except _InvalidEvidence:
        raise
    except (ValueError, RecursionError):
        raise _InvalidEvidence("An index, manifest or observation contains unreadable JSON.") from None
    _require(isinstance(data, dict), "Expected a JSON object.")
    return data


def _read_regular(path: Path) -> bytes:
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            _require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "Expected a regular evidence file.")
            return stream.read()
    except (OSError, ValueError) as error:
        if isinstance(error, _InvalidEvidence):
            raise
        raise _InvalidEvidence("An evidence file is unavailable.") from None


def _artifact(root: Path, ref, label: str) -> bytes:
    _require(isinstance(ref, dict) and _matches(_HASH, ref.get("sha256")),
             f"The {label} digest reference is missing or invalid.")
    name = ref.get("path")
    _require(isinstance(name, str) and bool(name), f"The {label} path is missing.")
    relative = Path(name)
    _require(not relative.is_absolute() and ".." not in relative.parts,
             f"The {label} path leaves the comparison directory.")
    try:
        path = (root / relative).resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise _InvalidEvidence(f"The {label} file is unavailable.") from None
    _require(path.is_relative_to(root), f"The {label} path leaves the comparison directory.")
    raw = _read_regular(path)
    _require(sha256(raw).hexdigest() == ref["sha256"], f"The {label} digest does not match.")
    return raw


def _same_fields(expected: dict, actual: dict) -> bool:
    return all(actual.get(key) == value for key, value in expected.items())


def _timestamp(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return datetime.fromisoformat(value).utcoffset() == timedelta(0)
    except ValueError:
        return False


def _has_keys(value, keys: set[str]) -> bool:
    return isinstance(value, dict) and value.keys() == keys


def _valid_image(service: str, image) -> bool:
    if not _has_keys(image, {"reference", "image_id", "platform"}):
        return False
    reference = re.compile(rf"docker\.io/library/{service}:[0-9A-Za-z_][0-9A-Za-z._-]{{0,127}}@sha256:[a-f0-9]{{64}}")
    return (_matches(reference, image["reference"]) and _matches(_IMAGE_ID, image["image_id"])
            and _matches(_IMAGE_PLATFORM, image["platform"]))


def _validate_start(start: dict, manifest: dict) -> None:
    invocation = start.get("invocation")
    _require(_has_keys(invocation, {"command", "arguments"}) and invocation["command"] == "retry-lab compare",
             "A sanitized comparison invocation is missing.")
    arguments = invocation["arguments"]
    _require(_has_keys(arguments, {"project", "scenario", "mode", "output"})
             and _matches(_PROJECT, arguments["project"])
             and arguments["output"] == "<fresh-output>"
             and _same_fields({"scenario": manifest["scenario"], "mode": manifest["mode"]}, arguments),
             "The sanitized comparison arguments are invalid.")

    source = start.get("source")
    _require(_has_keys(source, {"revision", "working_tree"}), "The source revision and working-tree state are missing.")
    state, revision = source["working_tree"], source["revision"]
    _require((state == "unknown" and revision is None)
             or (state in ("clean", "dirty") and _matches(_REVISION, revision)),
             "The source revision and working-tree state are invalid.")

    dependencies = start.get("dependencies")
    _require(_has_keys(dependencies, {"python", "interpreter", "platform", "architecture", "packages", "uv_lock_sha256"})
             and _matches(_VERSION, dependencies["python"])
             and all(_matches(_NAME, dependencies[name]) for name in ("interpreter", "platform", "architecture"))
             and _matches(_HASH, dependencies["uv_lock_sha256"])
             and _has_keys(dependencies["packages"], {"aio-pika", "aiormq", "psycopg"})
             and all(_matches(_VERSION, version) for version in dependencies["packages"].values()),
             "The Python platform, dependency versions or lock digest are missing or invalid.")

    images = start.get("images")
    _require(_has_keys(images, {"postgres", "rabbitmq"})
             and all(_valid_image(service, image) for service, image in images.items()),
             "The verified service image tags, digests or platforms are missing or invalid.")

    deadlines = start.get("deadlines_seconds")
    _require(isinstance(deadlines, dict) and _DEADLINES <= deadlines.keys() <= _DEADLINES | _EXTRA_DEADLINES
             and all(type(seconds) in (int, float) and isfinite(seconds) and seconds > 0
                     for seconds in deadlines.values()),
             "The recorded phase deadlines are missing or invalid.")


def _load_trace(index: dict, leg: dict, mode: str, root: Path) -> tuple[dict, list[dict]]:
    manifest = _object(_artifact(root, leg.get("manifest"), "run manifest"))
    _require(_matches(_ID, manifest.get("run_id")), "The run ID is missing or invalid.")
    identity = {
        "schema_version": 1, "comparison_id": index["comparison_id"],
        "scenario": index["scenario"], "mode": mode, "run_id": manifest["run_id"],
    }
    _require(type(manifest.get("schema_version")) is int and _same_fields(identity, manifest),
             "The manifest belongs to a different run or comparison.")
    _require(leg.get("trace") == manifest.get("trace"), "The manifest and index cite different traces.")
    raw = _artifact(root, leg.get("trace"), "trace")
    _require(raw.endswith(b"\n"), "The trace is missing or truncated.")
    rows = [_object(line) for line in raw.splitlines()]
    last_elapsed = 0
    for seq, row in enumerate(rows, 1):
        elapsed = row.get("elapsed_ms")
        _require(type(row.get("schema_version")) is int and _same_fields(identity, row),
                 "A trace observation belongs to a different run or comparison.")
        _require(type(row.get("seq")) is int and row["seq"] == seq
                 and type(elapsed) is int and elapsed >= last_elapsed
                 and _timestamp(row.get("observed_at_utc")),
                 "The trace sequence or observation time is invalid.")
        _require(isinstance(row.get("details"), dict) and isinstance(row.get("event_type"), str),
                 "An observation has no typed details.")
        last_elapsed = elapsed

    _require(rows[0]["event_type"] == "run_started" and rows[-1]["event_type"] == "run_finished",
             "The trace is missing its start or finish observation.")
    start, finish = rows[0]["details"], rows[-1]["details"]
    _require(manifest.get("started") == start and start.get("namespace") == manifest["run_id"]
             and start.get("fault") == "postcommit-preack" and _matches(_HASH, start.get("fixture_sha256")),
             "The run identity, fixture digest or failure window is inconsistent.")
    _validate_start(start, manifest)
    refs = manifest.get("readback_refs")
    _require(isinstance(refs, list) and all(type(ref) is int for ref in refs)
             and refs == [row["seq"] for row in rows if row["event_type"] == "readback_observed"],
             "The manifest does not cite the recorded readback observations.")
    _require(finish.get("status") in _STATUSES
             and finish["status"] == leg.get("status") == manifest.get("status")
             and finish.get("reason") == leg.get("reason") == manifest.get("reason"),
             "The recorded finish and manifest disagree.")
    return manifest, rows


def _publish_identity(attempt: dict, confirm: dict, run_id: str) -> dict:
    _require(attempt.keys() == {"event_id", "operation_id", "attempt_id", "destination"}
             and all(_matches(_ID, attempt.get(key)) for key in ("event_id", "operation_id", "attempt_id"))
             and attempt["destination"] == f"retry-lab-{run_id}"
             and confirm == {**attempt, "status": "confirmed"},
             "The routed confirmation does not match the only publisher attempt.")
    return {key: attempt[key] for key in ("event_id", "operation_id")}


def _observation_gaps(rows: list[dict]) -> list[str]:
    counts: dict[str, int] = {}
    for row in rows:
        kind = row["event_type"]
        counts[kind] = counts.get(kind, 0) + 1
    return [f"Missing {count - counts.get(kind, 0)} {kind} observation(s)."
            for kind, count in _REQUIRED_EVENTS if counts.get(kind, 0) < count]


def _checkpoint_timeout_reason(manifest: dict, rows: list[dict]) -> str | None:
    reason = manifest.get("reason")
    if reason not in _CHECKPOINT_REASONS:
        return None

    # The legacy A10 trace recorded the primary failure as its finish reason.
    # The retained prefix and forced exit corroborate an unwitnessed checkpoint.
    prefix = ("run_started", "publish_attempted", "publish_confirmed", "worker_ready",
              "delivery_received", "commit_observed", "delivery_result", "worker_exited", "run_finished")
    if tuple(row["event_type"] for row in rows) != prefix:
        return None
    _, attempt, confirm, ready, delivery, commit, result, exited, _ = (row["details"] for row in rows)
    event = _publish_identity(attempt, confirm, manifest["run_id"])
    worker = ready.get("worker_id")
    observed = (
        _matches(_ID, worker)
        and all(_same_fields({**event, "worker_id": worker}, row) for row in (delivery, commit, result))
        and delivery.get("redelivered") is False and _matches(_HASH, delivery.get("body_sha256"))
        and type(delivery.get("channel_tag")) is int and delivery["channel_tag"] > 0
        and commit.get("boundary") == "outer_transaction"
        and isinstance(result.get("result"), dict) and isinstance(result.get("disposition"), str)
        and exited.get("worker_id") == worker and exited.get("forced") is True
        and type(exited.get("exit_code")) is int and exited["exit_code"] == -9
    )
    return reason if observed else None


def _recorded_deadline(manifest: dict, rows: list[dict]) -> tuple[str, str] | None:
    # The finish has already been tied to the manifest and hashed trace.
    phase = rows[-1]["details"].get("phase")
    if not isinstance(phase, str) or phase not in _DEADLINE_PHASES:
        return None
    reason = manifest["reason"]
    if phase == "checkpoint_observed":
        # The checkpoint timeout itself has stricter validation in _checkpoint_timeout_reason.
        waiting_for = ("commit_observed", "delivery_result")
    else:
        waiting_for = ("delivery_received" if phase == "redelivery" else phase,)
    if reason == f"Deadline expired during {phase}. {_INSPECT_FIRST}" or any(
        reason == f"Timed out awaiting {event}. {_INSPECT_FIRST}" for event in waiting_for
    ):
        return phase, reason
    if phase == "worker_exit" and reason == f"Worker exit could not be confirmed before the deadline. {_INSPECT_FIRST}":
        return phase, reason
    return None


def _causal_evidence(rows: list[dict], manifest: dict, *, live: bool = False) -> tuple[dict, list[dict], list[dict]]:
    by_kind: dict[str, list[dict]] = {}
    for row in rows:
        by_kind.setdefault(row["event_type"], []).append(row)
    required = _REQUIRED_EVENTS[:-1] if live else _REQUIRED_EVENTS
    if live:
        _require("run_finished" not in by_kind, "The supervisor outcome was already recorded.")
    for kind, count in required:
        _require(len(by_kind.get(kind, [])) == count,
                 f"Expected {count} {kind} observation(s).")
    _require(len(by_kind) == len(required), "The trace contains unsupported or conflicting observations.")
    _require(rows[0]["event_type"] == "run_started", "The first observation must identify the run start.")
    if not live:
        _require(manifest["status"] != "incomplete",
                 "The recorded run ended before verification was complete.")

    attempt, = by_kind["publish_attempted"]
    confirm, = by_kind["publish_confirmed"]
    ready, ready_next = by_kind["worker_ready"]
    first, replay = by_kind["delivery_received"]
    commit, commit_next = by_kind["commit_observed"]
    result, result_next = by_kind["delivery_result"]
    checkpoint, = by_kind["checkpoint_observed"]
    before, after = by_kind["readback_observed"]
    stopped, recovered = by_kind["worker_exited"]
    ack, = by_kind["ack_attempted"]
    chain = (attempt, confirm, ready, first, commit, result, checkpoint, before, stopped,
             ready_next, replay, commit_next, result_next, ack, after, recovered)
    _require(all(a["seq"] < b["seq"] for a, b in zip(chain, chain[1:])),
             "The publish, checkpoint, forced exit and recovery observations are out of order.")

    event = _publish_identity(attempt["details"], confirm["details"], manifest["run_id"])
    old_worker = ready["details"].get("worker_id")
    new_worker = ready_next["details"].get("worker_id")
    _require(_matches(_ID, old_worker) and _matches(_ID, new_worker) and old_worker != new_worker,
             "The replacement worker is not independently identified.")
    _require(all(_same_fields({**event, "worker_id": old_worker}, row["details"])
                 for row in (first, commit, result, checkpoint))
             and all(_same_fields({**event, "worker_id": new_worker}, row["details"])
                     for row in (replay, commit_next, result_next, ack)),
             "A worker observation does not match its delivery identity.")
    body_digest = first["details"].get("body_sha256")
    _require(_matches(_HASH, body_digest) and body_digest == replay["details"].get("body_sha256")
             and first["details"].get("redelivered") is False and replay["details"].get("redelivered") is True
             and all(type(row["details"].get("channel_tag")) is int and row["details"]["channel_tag"] > 0
                     for row in (first, replay)),
             "The original and redelivered body or broker metadata do not match.")
    _require(all(row["details"].get("boundary") == "outer_transaction" for row in (commit, commit_next))
             and _same_fields({"name": "postcommit-preack", "preceding": "outer_commit"}, checkpoint["details"]),
             "The named checkpoint does not follow the outer commit.")
    _require(stopped["details"].get("forced") is True
             and type(stopped["details"].get("exit_code")) is int and stopped["details"]["exit_code"] == -9
             and stopped["details"].get("worker_id") == old_worker
             and recovered["details"].get("forced") is False
             and type(recovered["details"].get("exit_code")) is int and recovered["details"]["exit_code"] == 0
             and recovered["details"].get("worker_id") == new_worker,
             "The original forced exit or recovered worker exit was not observed.")
    _require(ack["details"] == {**event, "worker_id": new_worker, "broker_receipt": "unknown"},
             "The client acknowledgment attempt has unsupported settlement evidence.")

    readbacks = [before["details"], after["details"]]
    refs = manifest.get("readback_refs")
    _require(isinstance(refs, list) and all(type(ref) is int for ref in refs)
             and refs == [before["seq"], after["seq"]],
             "The manifest does not cite both observed readbacks.")
    for phase, readback in zip(("at_checkpoint", "after_recovery"), readbacks):
        _require(_same_fields({"phase": phase, "provenance": "independent_postgresql"}, readback)
                 and isinstance(readback.get("state"), dict),
                 "An independent PostgreSQL readback is missing, substituted or out of phase.")
    for row in (result, result_next):
        _require(isinstance(row["details"].get("result"), dict)
                 and _matches(_ID, row["details"].get("disposition")),
                 "A recorded delivery result or disposition is missing.")
    return event, readbacks, [result["details"], result_next["details"]]


def _records(state: dict, key: str, **fields) -> list[dict]:
    records = state.get(key)
    _require(isinstance(records, list), f"The independent readback lacks the {key} list.")
    _require(all(isinstance(record, dict) and all(type(record.get(name)) is expected
                for name, expected in fields.items()) for record in records),
             f"An independent {key} record is missing typed fields.")
    return records


def _inventory(before: dict, after: dict, mode: str, operation_id: str) -> tuple[bool, dict, str | None, str | None]:
    reservations = [
        _records(state, "reservations", reservation_id=str, operation_id=str, item_id=str, quantity=int)
        for state in (before, after)
    ]
    _require(all(type(state.get("stock")) is int for state in (before, after)),
             "The independent stock observations are missing.")
    first, recovered = reservations
    if len(first) != 1 or len(recovered) != (2 if mode == "naive" else 1):
        return False, {}, None, None

    original = first[0]
    ids = [row["reservation_id"] for row in recovered]
    payload = {key: original[key] for key in ("item_id", "quantity")}
    matching = (
        before["stock"] == 9 and after["stock"] == (8 if mode == "naive" else 9)
        and original in recovered and len(set(ids)) == len(ids)
        and payload["quantity"] == 1
        and all(_same_fields({**payload, "operation_id": operation_id}, row) for row in [original, *recovered])
    )
    original_id = original["reservation_id"]
    next_id = next((value for value in ids if value != original_id), original_id)
    return matching, payload, original_id, next_id


def _scheduling(before: dict, after: dict, operation_id: str) -> tuple[bool, dict, str | None, str | None]:
    appointments = [
        _records(state, "appointments", appointment_id=str, operation_id=str, location_id=str,
                 patient_id=str, slot_start_utc=str) for state in (before, after)
    ]
    allocations = [
        _records(state, "allocations", appointment_id=str, resource_kind=str, resource_id=str,
                 slot_start_utc=str) for state in (before, after)
    ]
    conflicts = [_records(state, "conflicts") for state in (before, after)]
    if any(len(rows) != 1 for rows in appointments) or any(len(rows) != 4 for rows in allocations):
        return False, {}, None, None

    appointment = appointments[0][0]
    appointment_id = appointment["appointment_id"]
    slot = appointment["slot_start_utc"]
    resources = {row["resource_kind"]: row["resource_id"] for row in allocations[0]}
    kinds = {"patient", "provider", "room", "equipment"}
    if resources.keys() != kinds:
        return False, {}, None, None
    payload = {f"{kind}_id": resource for kind, resource in resources.items()}
    payload.update(location_id=appointment["location_id"], slot_start_utc=slot)
    matching = (
        appointments[0] == appointments[1] and all(row in allocations[1] for row in allocations[0])
        and appointment["operation_id"] == operation_id and not any(conflicts)
        and resources["patient"] == appointment["patient_id"]
        and all(row["appointment_id"] == appointment_id and row["slot_start_utc"] == slot
                for row in allocations[0])
    )
    return matching, payload, appointment_id, appointment_id


def _validate_result_fields(result: dict) -> None:
    status = result.get("status")
    _require(_matches(_ID, status), "An application result is missing its status.")
    for _, identifier, success in _SCENARIOS.values():
        if status == success:
            _require(_matches(_ID, result.get(identifier)),
                     "A successful application result is missing its record ID.")


def _verify_effect(
    manifest: dict, event: dict, readbacks: list[dict], results: list[dict],
) -> tuple[bool, dict | None]:
    mode, scenario = manifest["mode"], manifest["scenario"]
    operation_type, id_key, result_status = _SCENARIOS[scenario]
    before, after = (row["state"] for row in readbacks)
    receipts = [_records(state, "receipts", event_id=str, operation_id=str,
                         operation_type=str, logical_consumer_id=str) for state in (before, after)]
    stored = [_records(state, "results", operation_id=str, operation_type=str, result=dict)
              for state in (before, after)]
    for row in (*results, *stored[0], *stored[1]):
        _validate_result_fields(row["result"])

    if scenario == "inventory":
        effect_ok, payload, original_id, recovered_id = _inventory(before, after, mode, event["operation_id"])
    else:
        effect_ok, payload, original_id, recovered_id = _scheduling(before, after, event["operation_id"])
    # PostgreSQL normalizes booking timestamps. The two captured delivery
    # digests establish byte identity; this projection compares semantic inputs.
    if payload:
        envelope = Envelope(run_id=manifest["run_id"], scenario=scenario, operation_type=operation_type,
                            payload=payload, **event)
        payload = envelope.operation_semantics()["payload"]
    if not effect_ok:
        return False, None
    _require(_matches(_ID, original_id) and _matches(_ID, recovered_id),
             "An independent readback has an invalid domain record ID.")
    original_result = {id_key: original_id, "status": result_status}
    recovered_result = {id_key: recovered_id, "status": result_status}
    if mode == "naive" and scenario == "scheduling":
        recovered_result = {"status": "resource_conflict"}
    if mode == "protected":
        expected_receipts = [{**event, "operation_type": operation_type, "logical_consumer_id": "retry-lab"}]
        expected_stored = [{"operation_id": event["operation_id"], "operation_type": operation_type,
                            "result": original_result}]
    else:
        expected_receipts, expected_stored = [], []

    valid = (
        receipts == [expected_receipts, expected_receipts] and stored == [expected_stored, expected_stored]
        and _same_fields({"result": original_result, "disposition": "applied"}, results[0])
        and _same_fields({"result": recovered_result,
                          "disposition": "applied" if mode == "naive" else "replayed"}, results[1])
    )
    return valid, payload


def verify_complete_leg(
    manifest: dict, rows: list[dict], expected_payload: dict | None = None, *, live: bool = False,
) -> tuple[dict, bool, dict | None]:
    """Check postcommit proof, before the verdict when invoked by the supervisor."""
    event, readbacks, results = _causal_evidence(rows, manifest, live=live)
    matches, payload = _verify_effect(manifest, event, readbacks, results)
    if matches and expected_payload is not None:
        scenario = manifest["scenario"]
        envelope = Envelope(run_id=manifest["run_id"], scenario=scenario,
                            operation_type=_SCENARIOS[scenario][0], payload=expected_payload, **event)
        matches = payload == envelope.operation_semantics()["payload"]
    return event, matches, payload


def _read_v1_comparison(root: Path, index: dict) -> dict:
    report = {"status": "incomplete", "view": "recorded_replay",
              "scenario": None, "comparison_id": None, "source_scope": "diagnostic",
              "reasons": [], "gaps": [], "legs": {}}
    try:
        _require(type(index.get("schema_version")) is int and index["schema_version"] == 1
                 and index.get("scenario") in tuple(_SCENARIOS)
                 and _matches(_ID, index.get("comparison_id")) and index.get("status") in _STATUSES,
                 "The comparison index version, identity or status is invalid.")
        report.update(scenario=index["scenario"], comparison_id=index["comparison_id"])
        _artifact(root, index.get("report"), "recorded report")
        legs = index.get("legs")
        _require(isinstance(legs, dict) and set(legs) <= set(_MODES),
                 "The index does not contain valid comparison legs.")
        if not legs and index.get("incomplete_phase") == "service_readiness":
            reasons = index.get("reasons")
            _require(index["status"] == "incomplete" and index.get("source_scope") == "diagnostic"
                     and isinstance(reasons, list) and _READINESS_TIMEOUT in reasons,
                     "The recorded service-readiness timeout is inconsistent.")
            report.update(incomplete_phase="service_readiness", committed_effect="unknown",
                          reasons=[_READINESS_TIMEOUT],
                          gaps=[f"{mode} comparison leg did not start." for mode in _MODES])
            return report
    except (OSError, RuntimeError, _InvalidEvidence) as error:
        report["reasons"].append(str(error) if isinstance(error, _InvalidEvidence)
                                 else "The comparison directory is unavailable.")
        return report

    manifests, identities, payloads, incomplete, failed = [], [], [], [], []
    for mode in _MODES:
        try:
            leg = legs.get(mode)
            if leg is None:
                gap = f"{mode} The comparison leg is missing."
                report["gaps"].append(gap)
                incomplete.append(gap)
                continue
            _require(isinstance(leg, dict), "The comparison leg is invalid.")
            manifest, rows = _load_trace(index, leg, mode, root)
            manifests.append(manifest)
            report["legs"][mode] = {
                "run_id": manifest["run_id"], "trace": leg["trace"]["path"],
                "readback_refs": manifest.get("readback_refs"),
            }
            if manifest["status"] == "incomplete":
                report["gaps"].extend(f"{mode} {gap}" for gap in _observation_gaps(rows))
                reason = _checkpoint_timeout_reason(manifest, rows)
                diagnostic = ("checkpoint", reason) if reason else _recorded_deadline(manifest, rows)
                if diagnostic is None:
                    incomplete.append(f"{mode} The recorded run ended before verification was complete.")
                else:
                    phase, reason = diagnostic
                    report.update(incomplete_phase=phase, committed_effect="unknown")
                    incomplete.append(f"{mode} {reason}")
                continue
            event, valid, payload = verify_complete_leg(manifest, rows)
            identities.append(event)
            if payload is not None:
                payloads.append(payload)
            if not valid:
                failed.append(f"{mode} independent results contradict the expected effects.")
            elif manifest["status"] == "failed":
                incomplete.append(f"{mode} recorded failure is inconsistent with its observations.")
        except _InvalidEvidence as error:
            incomplete.append(f"{mode} {error}")
        except (ValueError, OverflowError, RecursionError):
            incomplete.append(f"{mode} evidence contains an invalid value.")

    if ((len(identities) == 2 and identities[0] != identities[1])
            or (len(payloads) == 2 and payloads[0] != payloads[1])):
        incomplete.append("The legs do not contain matching recorded request identities and inputs.")
    if len(manifests) == 2:
        naive, protected = manifests
        start, next_start = naive["started"], protected["started"]
        if naive["run_id"] == protected["run_id"]:
            incomplete.append("Comparison legs do not have distinct run namespaces.")
        for key, label in (("fixture_sha256", "fixture digest"), ("fault", "failure window"),
                           ("dependencies", "dependency and lock identity"), ("images", "service images"),
                           ("deadlines_seconds", "phase deadlines"), ("source", "source identity")):
            if start[key] != next_start[key]:
                incomplete.append(f"Comparison legs disagree on the recorded {label}.")
        if start["invocation"]["arguments"]["project"] != next_start["invocation"]["arguments"]["project"]:
            incomplete.append("Comparison legs use different owned projects.")
        if start["source"] == next_start["source"] and start["source"]["working_tree"] == "clean":
            report["source_scope"] = "committed"
    if not incomplete and (index["status"] == "incomplete"
                           or (index["status"] == "failed" and not failed)):
        incomplete.append("The recorded comparison status is inconsistent with its observations.")
    report["status"] = "incomplete" if incomplete else "failed" if failed else "verified"
    report["reasons"] = incomplete + failed
    if incomplete:
        report["committed_effect"] = "unknown"
    return report


# V2 uses the same committed business checks as Alpha, with broker-native causal proof.
_BROKER_PHASES = {
    "initial": "initial readback", "at_checkpoint": "checkpoint readback",
    "after_recovery": "recovery readback",
}


def _broker_result(gap: str | None = None) -> dict:
    return {
        "status": "incomplete", "gaps": [gap] if gap else [], "contradictions": [],
        "committed_effect": "unknown",
        "proof": {"publication": None, "deliveries": [], "application_results": [], "readbacks": {},
                  "acknowledgment": None, "checkpoint": None, "worker_exit": None},
    }


def _one(rows, name, *, gaps=None):
    reason = f"Expected exactly one {name} observation."
    if not rows and gaps is not None:
        gaps.append(reason)
        return None
    _require(len(rows) == 1, reason)
    return rows[0]


def _worker_event(rows, worker, name, *, gaps):
    return _one([row for row in rows if row["details"]["worker_id"] == worker], name, gaps=gaps)


def _in_order(rows) -> None:
    known = [row for row in rows if row is not None]
    _require(all(first["seq"] < second["seq"] for first, second in zip(known, known[1:])),
             "The trial observations are out of causal order.")


def _match_broker_worker(rows, worker, identities) -> None:
    expected = {"worker_id": worker, **identities}
    _require(all(_same_fields(expected, row["details"]) for row in rows if row is not None),
             "The worker, event or operation does not match its trial delivery.")


def _broker_readback(events, phase, *, gaps=None):
    return _one([row for row in events["readback_observed"] if row["details"]["phase"] == phase],
                _BROKER_PHASES[phase], gaps=gaps)


def _record_broker_readback(proof, snapshot):
    details = snapshot["details"]
    proof["readbacks"][details["phase"]] = {"seq": snapshot["seq"], **details["state"]}


def _inventory_values(checkpoint, row, payload, mode, operation_id):
    expected_stock = 9 if checkpoint or mode == "protected" else 8
    expected_rows = 1 if checkpoint or mode == "protected" else 2
    state = row["details"]["state"]
    records = state["reservations"]
    label = "Checkpoint" if checkpoint else "Recovery"
    issues = []
    if state["stock"] != expected_stock:
        issues.append(f"{label} stock was {state['stock']}. Expected {expected_stock}.")
    if state["item_id"] != payload["item_id"]:
        issues.append(f"{label} readback identified a different inventory item.")
    if len(records) != expected_rows:
        issues.append(f"{label} had {len(records)} reservation records. Expected {expected_rows}.")
    if (len({row["reservation_id"] for row in records}) != len(records)
            or any(not _same_fields({**payload, "operation_id": operation_id}, row) for row in records)):
        issues.append(f"{label} reservation records did not match the intended distinct rows and quantity.")
    if state["conflicts"]:
        issues.append(f"{label} contained unexpected identity conflicts.")
    return issues


def _booking_snapshot(snapshot, payload, operation_id, label, contradictions):
    """Check the exact appointment and allocation rows witnessed at one phase."""
    appointments = snapshot["appointments"]
    expected = {"operation_id": operation_id, "patient_id": payload["patient_id"],
                "location_id": payload["location_id"], "slot_start_utc": payload["slot_start_utc"]}
    if len(appointments) != 1 or not _same_fields(expected, appointments[0]):
        contradictions.append(f"{label} did not contain the single expected appointment.")
        return None
    appointment_id = appointments[0]["appointment_id"]
    expected_allocations = [
        {"appointment_id": appointment_id, "resource_kind": kind, "resource_id": payload[f"{kind}_id"],
         "slot_start_utc": payload["slot_start_utc"]}
        for kind in ("equipment", "patient", "provider", "room")
    ]
    if sorted(snapshot["allocations"], key=lambda row: row["resource_kind"]) != expected_allocations:
        contradictions.append(f"{label} allocation records did not match the four original booking resources.")
    if snapshot["conflicts"]:
        contradictions.append(f"{label} contained unexpected identity conflicts.")
    return appointment_id


def _check_booking_result(result, expected_id, label, gaps, contradictions):
    try:
        _validate_result_fields(result)
    except _InvalidEvidence as error:
        gaps.append(f"{label}: {error}")
        return
    if result["status"] != "booked" or set(result) != {"status", "appointment_id"}:
        contradictions.append(f"{label} did not contain a booked result with its appointment ID.")
    elif expected_id is not None and result["appointment_id"] != expected_id:
        contradictions.append(f"{label} recorded a different appointment ID from the original.")


def _check_booking_metadata(snapshot, envelope, appointment_id, label, protected, gaps, contradictions):
    if not protected:
        if snapshot["receipts"] or snapshot["results"]:
            contradictions.append(f"{label} naïve booking contained protected receipt or result records.")
        return
    identity = {"operation_type": envelope.operation_type, "operation_id": envelope.operation_id}
    expected = {**identity, "event_id": envelope.event_id, "logical_consumer_id": "retry-lab"}
    if snapshot["receipts"] != [expected]:
        contradictions.append(f"{label} durable receipt did not match the protected booking request.")
    stored = snapshot["results"]
    if len(stored) != 1 or not _same_fields(identity, stored[0]):
        contradictions.append(f"{label} durable result records did not match the protected booking request.")
    for row in stored:
        _check_booking_result(row["result"], appointment_id, f"{label} durable result", gaps, contradictions)


def _native_broker_delivery(broker, accepted, delivery, destination, number):
    native = delivery["details"]["native"]
    if broker == "rabbitmq":
        _require(native["redelivered"] is (number == 2), "RabbitMQ did not identify the required original or redelivered message.")
    else:
        expected = {"stream": destination["stream"], "consumer": destination["consumer"],
                    "stream_sequence": accepted["details"]["native"]["stream_sequence"], "delivery_count": number}
        _require(_same_fields(expected, native), "JetStream delivery did not match the accepted stream and durable consumer.")


def _check_protected_inventory_results(envelope, payload, snapshots, deliveries, gaps, contradictions):
    original = snapshots[0]["reservations"]
    request = {"operation_id": envelope.operation_id, "operation_type": envelope.operation_type}
    expected_receipt = {**request, "event_id": envelope.event_id, "logical_consumer_id": "retry-lab"}
    original_id = None
    if len(original) == 1 and _same_fields({**payload, "operation_id": envelope.operation_id}, original[0]):
        original_id = original[0]["reservation_id"]

    def compare_result(result, label):
        try:
            _validate_result_fields(result)
        except _InvalidEvidence as error:
            gaps.append(f"{label}: {error}")
            return
        if result["status"] != "reserved":
            contradictions.append(f"{label} reported {result['status']}. Expected reserved.")
        elif original_id is not None and result["reservation_id"] != original_id:
            contradictions.append(f"{label} recorded a different reservation ID from the original.")
        elif set(result) != {"status", "reservation_id"}:
            contradictions.append(f"{label} included unexpected fields for a reserved result.")

    for label, disposition, delivery in zip(
        ("Original protected application result", "Protected replay application result"),
        ("applied", "replayed"),
        deliveries,
    ):
        compare_result(delivery["result"], label)
        if delivery["disposition"] != disposition:
            contradictions.append(f"{label} had disposition {delivery['disposition']}. Expected {disposition}.")

    for phase, snapshot in zip(("Checkpoint", "Recovery"), snapshots):
        if snapshot["receipts"] != [expected_receipt]:
            contradictions.append(f"{phase} durable receipt did not match the protected request.")
        results = snapshot["results"]
        if len(results) == 1 and _same_fields(request, results[0]):
            compare_result(results[0]["result"], f"{phase} durable result")
        else:
            contradictions.append(f"{phase} durable result records did not match the protected request.")
            for entry in results:
                try:
                    _validate_result_fields(entry["result"])
                except _InvalidEvidence as error:
                    gaps.append(f"{phase} durable result: {error}")


def _broker_effects(manifest, rows, proof, gaps, contradictions):
    from collections import defaultdict
    from signal import SIGKILL

    from .contracts import matches_inventory_seed, matches_scheduling_seed

    events = defaultdict(list)
    for row in rows:
        events[row["event_type"]].append(row)

    start = _one(events["run_started"], "trial start")
    started = start["details"]
    _require(started["fault"] == "postcommit-preack", "The recorded failure boundary is outside this comparison.")
    scheduling = manifest["scenario"] == "scheduling"
    protected = manifest["mode"] == "protected"
    envelope = Envelope(manifest["run_id"], manifest["scenario"], **started["request"])
    payload = envelope.operation_semantics()["payload"]
    if not scheduling:
        _require(started["seed"] == {"item_id": payload["item_id"], "stock": 10} and payload["quantity"] == 1,
                 "The recorded trial inputs are outside the baseline inventory fixture.")
    body_digest = sha256(envelope.to_bytes()).hexdigest()
    identities = {"event_id": envelope.event_id, "operation_id": envelope.operation_id}

    initial = _broker_readback(events, "initial", gaps=gaps if scheduling and events["publish_attempted"] else None)
    _in_order((start, initial, *events["publish_attempted"]))
    if initial is not None:
        _record_broker_readback(proof, initial)
        if scheduling:
            _require(matches_scheduling_seed(initial["details"]["state"], started["seed"]),
                     "The initial independent scheduling scope was not empty.")
        else:
            _require(matches_inventory_seed(initial["details"]["state"], started["seed"]),
                     "The initial independent inventory did not match a fresh fixture namespace.")
    attempt = _one(events["publish_attempted"], "publisher attempt")
    acceptance = _one(events["publish_confirmed"], "publisher acceptance")
    _require(not events["publish_failed"] and _same_fields(identities, attempt["details"])
             and _same_fields(attempt["details"], acceptance["details"]),
             "The broker acceptance does not match the only publisher attempt.")
    broker = manifest["broker"]
    native_acceptance = acceptance["details"]["native"]
    destination = manifest["destination"]
    if broker == "rabbitmq":
        _require(native_acceptance["routed"] is True, "RabbitMQ did not confirm a routed publication.")
    else:
        _require(native_acceptance["stream"] == destination["stream"] and not native_acceptance.get("duplicate", False),
                 "JetStream did not accept an original publication on the intended stream.")
    _in_order((start, initial, attempt, acceptance))
    proof["publication"] = {
        "attempt_seq": attempt["seq"], "acceptance_seq": acceptance["seq"],
        "attempt_id": attempt["details"]["attempt_id"], "destination": destination, "native": native_acceptance,
    }

    readiness, deliveries, commits, results = (
        events[kind] for kind in ("worker_ready", "delivery_received", "commit_observed", "delivery_result")
    )
    paired = (readiness, deliveries) if scheduling else (readiness, deliveries, commits, results)
    _require(all(paired), "First-worker readiness, delivery, commit or result evidence is missing.")
    ready, first = readiness[0], deliveries[0]
    original_worker = ready["details"]["worker_id"]
    if scheduling:
        committed = _worker_event(commits, original_worker, "original outer commit", gaps=gaps)
        original_result = _worker_event(results, original_worker, "original application result", gaps=gaps)
    else:
        committed, original_result = commits[0], results[0]
        checkpoint = _one(events["checkpoint_observed"], "postcommit checkpoint")
    if committed is not None:
        _require(committed["details"]["boundary"] == "outer_transaction", "The original outer commit was not observed.")
    _match_broker_worker((first, committed, original_result), original_worker, identities)
    _native_broker_delivery(broker, acceptance, first, destination, 1)
    _require(first["details"]["body_sha256"] == body_digest, "The original delivery does not match the encoded request.")
    _in_order((acceptance, ready, first, committed, original_result))
    if scheduling:
        # A deliberately withheld checkpoint still leaves an attributable publication and first delivery.
        proof["request"] = {"published": started["request"], "canonical_intent": envelope.operation_semantics()}
        proof["deliveries"].append({"seq": first["seq"], **first["details"]})
        if original_result is not None:
            proof["application_results"].append({"seq": original_result["seq"], **original_result["details"]})

        has_later_proof = len(readiness) > 1 or any(
            row["details"]["phase"] != "initial" for row in events["readback_observed"]
        )
        if not events["checkpoint_observed"] and not has_later_proof:
            # The intentional omission stops here. Retain any confirmed original exit in that trace.
            exits = [row for row in events["worker_exited"] if row["details"]["worker_id"] == original_worker]
            anchor = original_result or committed or first
            if len(exits) == 1 and exits[0]["seq"] > anchor["seq"] and _same_fields(
                {"exit_code": -SIGKILL, "forced": True}, exits[0]["details"]
            ):
                proof["worker_exit"] = {"seq": exits[0]["seq"], **exits[0]["details"]}
        checkpoint = _one(events["checkpoint_observed"], "postcommit checkpoint",
                          gaps=gaps if has_later_proof else None)
    if checkpoint is not None:
        _require(_same_fields({"name": "postcommit-preack", "preceding": "outer_commit"}, checkpoint["details"]),
                 "The named checkpoint was not reached after the outer transaction committed.")
        _match_broker_worker((checkpoint,), original_worker, identities)
        _in_order((first, committed, original_result, checkpoint))
    if not scheduling:
        proof["deliveries"].append({"seq": first["seq"], **first["details"]})
        proof["application_results"].append({"seq": original_result["seq"], **original_result["details"]})

    parked = _broker_readback(events, "at_checkpoint", gaps=gaps if scheduling and len(readiness) > 1 else None)
    _in_order((first, committed, original_result, checkpoint, parked))
    if checkpoint is not None:
        proof["checkpoint"] = {"seq": checkpoint["seq"], "name": checkpoint["details"]["name"]}
    before = None
    appointment_id = None
    if parked is not None:
        other_worker_events = (*events["ack_attempted"], *events["ack_receipt"], *events["terminal_reject_attempted"],
                               *events["worker_exited"], *(row for pair in paired for row in pair[1:]))
        if scheduling:
            other_worker_events += tuple(row for row in (*commits, *results)
                                         if row["details"]["worker_id"] != original_worker)
        _require(all(row["seq"] > parked["seq"] for row in other_worker_events),
                 "Unexpected exit, acknowledgment or extra delivery preceded the parked checkpoint readback.")
        _record_broker_readback(proof, parked)
        before = parked["details"]["state"]
        if scheduling:
            appointment_id = _booking_snapshot(before, payload, envelope.operation_id, "Checkpoint", contradictions)
            _check_booking_metadata(before, envelope, appointment_id, "Checkpoint", protected, gaps, contradictions)
        else:
            contradictions.extend(_inventory_values(True, parked, payload, manifest["mode"], envelope.operation_id))
    if scheduling and original_result is not None:
        details = original_result["details"]
        _check_booking_result(details["result"], appointment_id, "Original scheduling result", gaps, contradictions)
        if details["disposition"] != "applied":
            contradictions.append("The original scheduling result was not applied.")

    _require(all(len(pair) == 2 for pair in paired),
             "Expected exactly two worker readiness, delivery, commit and result observations.")
    stopped = _worker_event(events["worker_exited"], original_worker, "confirmed original worker exit",
                            gaps=gaps if scheduling else None)
    replacement_ready, replay = readiness[1], deliveries[1]
    replacement = replacement_ready["details"]["worker_id"]
    _require(replacement != original_worker
             and (stopped is None or _same_fields({"exit_code": -SIGKILL, "forced": True}, stopped["details"])),
             "The forced original exit or distinct replacement was not confirmed.")
    if scheduling:
        _require(all(row["details"]["worker_id"] in (original_worker, replacement) for row in (*commits, *results)),
                 "A commit or application result was attributed to an unexpected worker.")
        replay_commit = _worker_event(commits, replacement, "replacement outer commit", gaps=gaps)
        replay_result = _worker_event(results, replacement, "replacement application result", gaps=gaps)
    else:
        replay_commit, replay_result = commits[1], results[1]
    if replay_commit is not None:
        _require(replay_commit["details"]["boundary"] == "outer_transaction",
                 "The replacement outer commit was not observed.")
    _require(replay["details"]["body_sha256"] == body_digest,
             "The replacement delivery did not carry the unchanged request.")
    _native_broker_delivery(broker, acceptance, replay, destination, 2)
    if broker == "jetstream":
        _require(replay["details"]["native"]["consumer_sequence"] > first["details"]["native"]["consumer_sequence"],
                 "The JetStream consumer sequence did not advance on recovery.")
    _match_broker_worker((replay, replay_commit, replay_result), replacement, identities)
    _in_order((first, committed, original_result, checkpoint, parked, stopped, replacement_ready, replay,
               replay_commit, replay_result))
    if stopped is not None:
        proof["worker_exit"] = {"seq": stopped["seq"], **stopped["details"]}
    proof["deliveries"].append({"seq": replay["seq"], **replay["details"]})
    if replay_result is not None:
        proof["application_results"].append({"seq": replay_result["seq"], **replay_result["details"]})
    if scheduling and replay_result is not None:
        details = replay_result["details"]
        if protected:
            _check_booking_result(details["result"], appointment_id, "Protected scheduling replay", gaps, contradictions)
            if details["disposition"] != "replayed":
                contradictions.append("The protected scheduling result was not replayed.")
        else:
            try:
                _validate_result_fields(details["result"])
            except _InvalidEvidence as error:
                gaps.append(f"Naïve scheduling replay: {error}")
            else:
                if details["result"] != {"status": "resource_conflict"} or details["disposition"] != "applied":
                    contradictions.append("Naïve scheduling replay did not return an applied resource_conflict.")

    # A missing attempt or result is a proof gap. Ordered, independently scoped readbacks still show what was stored.
    ack = _one(events["ack_attempted"], "replacement acknowledgment attempt", gaps=gaps if scheduling else None)
    receipts = events["ack_receipt"]
    _require(len(receipts) <= 1, "Unexpected acknowledgment receipt evidence was recorded.")
    if broker == "rabbitmq" and receipts:
        _require(receipts[0]["details"]["broker_receipt"] == "unknown",
                 "The RabbitMQ client did not establish a broker acknowledgment receipt.")
    _match_broker_worker((ack, *receipts), replacement, identities)
    _in_order((replay, replay_commit, replay_result, ack, *receipts))
    if ack is not None or receipts:
        proof["acknowledgment"] = {
            "attempt_seq": ack["seq"] if ack is not None else None,
            "receipt_seq": receipts[0]["seq"] if receipts else None,
            "receipt": receipts[0]["details"]["broker_receipt"] if receipts else "unknown",
        }

    recovered = _broker_readback(events, "after_recovery")
    _in_order((replay, replay_commit, replay_result, ack, *receipts, recovered, *events["run_finished"]))
    _record_broker_readback(proof, recovered)
    after = recovered["details"]["state"]
    if scheduling:
        _booking_snapshot(after, payload, envelope.operation_id, "Recovery", contradictions)
        if before is not None:
            if before["appointments"] != after["appointments"]:
                contradictions.append("Recovery changed the original committed appointment.")
            if sorted(before["allocations"], key=lambda row: tuple(sorted(row.items()))) != sorted(
                after["allocations"], key=lambda row: tuple(sorted(row.items()))
            ):
                contradictions.append("Recovery changed the original allocation records.")
        _check_booking_metadata(after, envelope, appointment_id, "Recovery", protected, gaps, contradictions)
    else:
        contradictions.extend(_inventory_values(False, recovered, payload, manifest["mode"], envelope.operation_id))
        _check_inventory_recovery(manifest, envelope, payload, before, after, original_result, replay_result,
                                  parked, recovered, gaps, contradictions)

    # Cleanup happens after the readback and cannot erase already-attributed facts.
    exited = _one([row for row in events["worker_exited"] if row is not stopped],
                  "confirmed replacement worker exit")
    _require(_same_fields({"worker_id": replacement, "exit_code": 0, "forced": False}, exited["details"]),
             "The normal replacement exit was not confirmed.")
    _in_order((recovered, exited, *events["run_finished"]))
    _require(not (events["terminal_reject_attempted"] or events["worker_error"]),
             "An unexpected terminal rejection or worker error occurred during recovery.")


def _check_inventory_recovery(manifest, envelope, payload, before, after, original_result, replay_result,
                              parked, recovered, gaps, contradictions):
    original = before["reservations"]
    if len(original) == 1 and original[0] not in after["reservations"]:
        contradictions.append("Recovery did not retain the original committed reservation.")
    deliveries = (original_result["details"], replay_result["details"])
    if manifest["mode"] == "protected":
        _check_protected_inventory_results(envelope, payload, (before, after), deliveries, gaps, contradictions)
    elif contradictions:
        # A business contradiction cannot fill a gap in the required result evidence.
        for row in (*deliveries, *before["results"], *after["results"]):
            _validate_result_fields(row["result"])
    else:
        matches, observed_payload = _verify_effect(
            manifest, {"event_id": envelope.event_id, "operation_id": envelope.operation_id},
            [parked["details"], recovered["details"]],
            [original_result["details"], replay_result["details"]],
        )
        if not matches or observed_payload != payload:
            contradictions.append("Recovery application result or durable receipt did not match the expected reservation.")

def _broker_trial(manifest, rows, *, live=False):
    from .comparison_evidence import SOURCE_CHANGED, EvidenceError, validate_broker_trace

    result = _broker_result()
    try:
        validate_broker_trace(manifest, rows, live=live)
    except (EvidenceError, KeyError, TypeError, ValueError) as error:
        gap = str(error) if isinstance(error, EvidenceError) else "Trial evidence has invalid structure."
        result["gaps"].append(gap)
        return result, False
    try:
        _broker_effects(manifest, rows, result["proof"], result["gaps"], result["contradictions"])
    except (ValueError, KeyError, TypeError) as error:
        gap = str(error) if isinstance(error, _InvalidEvidence) else "A trial observation could not be verified."
        result["gaps"].append(gap)
    if not live:
        deadline_failure = _recorded_broker_deadline(manifest, rows)
        if deadline_failure:
            phase, reason = deadline_failure
            result["incomplete_phase"] = phase
            if reason not in result["gaps"]:
                result["gaps"].append(reason)
        if "source_after" in rows[-1]["details"]:
            result["gaps"].append(SOURCE_CHANGED)
            if _recorded_broker_phase(rows) == "source_identity":
                result["incomplete_phase"] = "source_identity"
    if not result["gaps"]:
        result["status"] = "failed" if result["contradictions"] else "verified"
        result["committed_effect"] = "observed"
    return result, True


def verify_broker_trial(manifest: dict, rows, *, live: bool = False) -> dict:
    """Assess a v2 trial from attributable observations, without trusting its prior verdict."""
    result, _ = _broker_trial(manifest, rows, live=live)
    return result


def _shared_trial_scope(started, scenario):
    dependencies = dict(started["dependencies"])
    dependencies["packages"] = {key: value for key, value in dependencies["packages"].items() if key != "nats-py"}
    deadlines = {key: value for key, value in started["deadlines_seconds"].items() if key != "ack_wait"}
    request = started["request"]
    canonical = (Envelope(started["namespace"], scenario, **request).operation_semantics()
                 if scenario == "scheduling" else {key: request[key] for key in ("operation_type", "payload")})
    return {
        "project": started["invocation"]["arguments"]["project"], "source and revision": started["source"],
        "fixture digest": started["fixture_sha256"], "fault": started["fault"], "seed": started["seed"],
        "canonical request": canonical,
        "common dependencies": dependencies, "PostgreSQL image": started["images"]["postgres"],
        "shared deadlines": deadlines,
    }


def _broker_service_scope(broker, started):
    service = "nats" if broker == "jetstream" else "rabbitmq"
    return (started["images"][service], started["dependencies"]["packages"].get("nats-py"),
            started["deadlines_seconds"].get("ack_wait"))


def verify_broker_comparison(index: dict, trials, *, unavailable=None) -> dict:
    """Match the four v2 trials while retaining independently supported contradictions."""
    from .comparison_evidence import BROKERS, MODES, SOURCE_CHANGED

    output = {"status": "incomplete", "gaps": [], "contradictions": [], "slots": {}}
    matrix = index.get("slots")
    if (not isinstance(matrix, dict) or matrix.keys() != set(BROKERS)
            or any(not isinstance(matrix[broker], dict) or matrix[broker].keys() != set(MODES) for broker in BROKERS)):
        output["gaps"].append("The comparison does not contain the exact four broker and mode slots.")
        return output

    scopes = []
    seen_runs = set()
    unavailable = unavailable or {}
    for broker in BROKERS:
        output["slots"][broker] = {}
        for mode in MODES:
            key = (broker, mode)
            slot = matrix[broker][mode]
            if key in unavailable:
                result = _broker_result(unavailable[key])
            elif key not in trials:
                result = _broker_result(slot.get("reason") or "The trial did not supply observations.")
                if slot["status"] == "unstarted":
                    result["status"] = "unstarted"
            else:
                manifest, rows = trials[key]
                expected = {"broker": broker, "mode": mode, "run_id": slot["run_id"],
                            "comparison_id": index["comparison_id"], "scenario": index["scenario"]}
                if not _same_fields(expected, manifest) or manifest["run_id"] in seen_runs:
                    result = _broker_result("The trial identity is reused or does not match its comparison slot.")
                else:
                    seen_runs.add(manifest["run_id"])
                    result, attributable = _broker_trial(manifest, rows)
                    if attributable:
                        started = manifest["started"]
                        scopes.append((broker, started))
                        for key, label in (("source", "source identity"), ("fixture_sha256", "fixture digest"),
                                           ("fault", "failure boundary")):
                            if started[key] != index[key]:
                                output["gaps"].append(f"The {broker} {mode} trial disagrees with the index {label}.")
            output["slots"][broker][mode] = result
            label = f"{broker} {mode}"
            output["gaps"].extend(f"{label} · {text}" for text in result["gaps"])
            output["contradictions"].extend(f"{label} · {text}" for text in result["contradictions"])

    if scopes:
        first_scope, *others = [_shared_trial_scope(started, index["scenario"]) for _, started in scopes]
        for field, value in first_scope.items():
            if any(scope[field] != value for scope in others):
                output["gaps"].append(f"Comparison trials disagree on recorded {field}.")
        for broker in BROKERS:
            service_scopes = [_broker_service_scope(broker, started) for candidate, started in scopes if candidate == broker]
            if len(service_scopes) == 2 and service_scopes[0] != service_scopes[1]:
                output["gaps"].append(f"The {broker} trials disagree on the broker service identity or native settings.")
    if "source_after" in index:
        output["gaps"].append(SOURCE_CHANGED)
    if not output["gaps"]:
        output["status"] = "failed" if output["contradictions"] else "verified"
    return output


_BROKER_INCOMPLETE_PHASES = {
    "initialize": "initialize", "initial": "initial_readback", "publish": "publish",
    "worker_ready": "worker_readiness", "delivery_received": "first_delivery",
    "commit_observed": "checkpoint", "delivery_result": "checkpoint", "checkpoint_observed": "checkpoint",
    "at_checkpoint": "checkpoint_readback", "worker_exit": "worker_exit", "redelivery": "redelivery",
    "ack_attempted": "acknowledgment", "after_recovery": "recovery_readback",
    "replacement_handling": "replacement_handling", "verification": "verification",
    "source_identity": "source_identity",
}


def _unavailable_index(gap: str, *, version: int | None = None) -> dict:
    report = {"status": "incomplete", "view": "recorded_replay", "source_scope": "diagnostic",
              "scenario": None, "comparison_id": None, "committed_effect": "unknown",
              "reasons": [gap], "gaps": [gap]}
    if version == 2:
        report.update(schema_version=2, slots={}, contradictions=[])
    else:
        report["legs"] = {}
    return report


def _recorded_broker_phase(rows: list[dict]) -> str | None:
    # The finish is attributed by the trace loader. Only admit established phase names.
    finish = rows[-1]["details"]
    if finish["status"] == "incomplete":
        return _BROKER_INCOMPLETE_PHASES.get(finish.get("phase"))
    return None


def _recorded_broker_deadline(manifest: dict, rows: list[dict]) -> tuple[str, str] | None:
    phase = _recorded_broker_phase(rows)
    if phase is None:
        return None
    finish = rows[-1]["details"]
    reason = finish["reason"]
    if finish.get("deadline_exceeded"):
        return phase, reason

    # Earlier v2 runs recorded a verification timeout as text only. Check the
    # elapsed trial budget before accepting it as a timeout rather than a verdict mismatch.
    limit = manifest["started"]["deadlines_seconds"].get("run")
    if (phase == "verification"
            and reason == "Deadline expired during verification. Inspect the retained evidence before retrying."
            and limit is not None and rows[-1]["elapsed_ms"] - rows[0]["elapsed_ms"] >= limit * 1000):
        return phase, reason
    return None


def _incomplete_broker_phase(checked: dict, rows: list[dict]) -> str | None:
    if checked["status"] != "incomplete":
        return None
    if "incomplete_phase" in checked:
        return checked["incomplete_phase"]
    for gap in checked["gaps"]:
        for phrase, phase in (
            ("postcommit checkpoint observation", "checkpoint"),
            ("checkpoint readback observation", "checkpoint_readback"),
            ("initial readback observation", "initial_readback"),
            ("recovery readback observation", "recovery_readback"),
            ("replacement acknowledgment attempt observation", "acknowledgment"),
            ("replacement application result observation", "replacement_handling"),
            ("replacement outer commit observation", "replacement_handling"),
        ):
            if phrase in gap:
                return phase
    return _recorded_broker_phase(rows)


def _read_v2_comparison(root: Path, index: dict) -> dict:
    from .comparison_evidence import (
        BROKERS, FIXTURE_SOURCE_UNVERIFIED, MODES, SCHEDULING_FIXTURE_SOURCE_UNVERIFIED, VERDICT_REASONS,
        EvidenceError, broker_source_scope,
        load_broker_trial, read_broker_report, render_broker_report, replay_index_slot_issues,
    )

    try:
        index_issues = replay_index_slot_issues(index)
    except EvidenceError as error:
        return _unavailable_index(f"The v2 comparison index is unavailable. {error}", version=2)

    trials = {}
    unavailable = dict(index_issues)
    for broker in BROKERS:
        for mode in MODES:
            key = broker, mode
            if key in index_issues:
                continue
            try:
                trial = load_broker_trial(root, index, broker, mode)
            except EvidenceError as error:
                unavailable[key] = str(error)
            else:
                if trial is not None:
                    trials[key] = trial
    summary = verify_broker_comparison(index, trials, unavailable=unavailable)
    source_scope = "diagnostic" if unavailable else broker_source_scope(index, trials)

    integrity = []
    if (index["status"] != summary["status"] or index["source_scope"] != source_scope
            or index["reason"] != VERDICT_REASONS[summary["status"]]):
        integrity.append("The recorded comparison verdict, reason or source scope disagrees with recomputed evidence.")
    for broker in BROKERS:
        for mode in MODES:
            key = broker, mode
            saved, checked = index["slots"][broker][mode], summary["slots"][broker][mode]
            if key not in unavailable and (
                not _same_fields({name: checked[name] for name in ("status", "gaps", "contradictions")}, saved)
                or ("incomplete_phase" in saved and saved["incomplete_phase"] != checked.get("incomplete_phase"))
            ):
                integrity.append(f"The recorded {broker} {mode} summary disagrees with recomputed evidence.")

    report_path = None
    try:
        saved_report = read_broker_report(root, index)
    except EvidenceError as error:
        integrity.append(f"The recorded comparison report is unavailable. {error}")
    else:
        report_path = index["report"]["path"]
        if not unavailable and saved_report != render_broker_report(index, summary):
            # Early inventory v2 reports omitted application-result lines.
            if index["scenario"] != "inventory" or saved_report != render_broker_report(
                index, summary, include_application_results=False,
            ):
                integrity.append("The recorded comparison report disagrees with recomputed evidence.")

    phases = {"source_identity"} if "source_after" in index else set()
    unstarted_phases = {
        _READINESS_TIMEOUT: "service_readiness", FIXTURE_SOURCE_UNVERIFIED: "source_identity",
        SCHEDULING_FIXTURE_SOURCE_UNVERIFIED: "source_identity",
    }
    for broker in BROKERS:
        for mode in MODES:
            key = broker, mode
            saved, checked = index["slots"][broker][mode], summary["slots"][broker][mode]
            checked.update(run_id=None, manifest=None, trace=None, readback_refs=[])
            if key in index_issues:
                continue
            checked["run_id"] = saved["run_id"]
            if key not in trials:
                phase = unstarted_phases.get(saved["reason"])
                if saved["status"] == "unstarted" and phase is not None:
                    checked["incomplete_phase"] = phase
                    phases.add(phase)
                continue
            manifest, rows = trials[key]
            checked.update(manifest=saved["manifest"]["path"], trace=saved["trace"]["path"],
                           readback_refs=manifest["readback_refs"])
            phase = _incomplete_broker_phase(checked, rows)
            if phase is not None:
                checked["incomplete_phase"] = phase
                phases.add(phase)
                recorded_phase = _recorded_broker_phase(rows)
                if recorded_phase is not None and recorded_phase != phase:
                    integrity.append(f"The recorded incomplete phase for {broker} {mode} disagrees with its proof.")

    summary.update(
        schema_version=2, view="recorded_replay", scenario=index["scenario"],
        comparison_id=index["comparison_id"], source=index["source"], source_scope=source_scope,
        report=report_path,
    )
    if index["scenario"] == "scheduling":
        summary.update(fixture_sha256=index["fixture_sha256"], fault=index["fault"])
    if "source_after" in index:
        summary["source_after"] = index["source_after"]
    if integrity:
        summary["status"] = "incomplete"
        summary["gaps"].extend(integrity)
    if summary["status"] == "incomplete":
        summary["committed_effect"] = "unknown"
        if len(phases) == 1:
            summary["incomplete_phase"] = phases.pop()
    summary["reasons"] = [*summary["gaps"], *summary["contradictions"]]
    return summary


def read_comparison(path: Path) -> dict:
    """Dispatch a contained v1 or v2 index without opening service connections."""
    from .comparison_evidence import EvidenceError, read_evidence_index

    try:
        target = path.expanduser()
        index_path = target / "comparison.json" if target.is_dir() else target
        root = index_path.parent.resolve(strict=True)
        index = read_evidence_index(root, index_path.name)
    except EvidenceError as error:
        return _unavailable_index(f"The comparison index is unavailable. {error}")
    except (OSError, RuntimeError, ValueError):
        return _unavailable_index("The comparison index is unavailable.")
    if type(index.get("schema_version")) is int and index["schema_version"] == 2:
        return _read_v2_comparison(root, index)
    return _read_v1_comparison(root, index)

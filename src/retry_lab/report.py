"""Recompute a comparison using only its recorded, digest-linked observations."""

from datetime import datetime, timedelta
from hashlib import sha256
import json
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
    _require(finish.get("status") in _STATUSES
             and finish["status"] == leg.get("status") == manifest.get("status")
             and finish.get("reason") == leg.get("reason") == manifest.get("reason"),
             "The recorded finish and manifest disagree.")
    return manifest, rows


def _causal_evidence(rows: list[dict], manifest: dict) -> tuple[dict, list[dict], list[dict]]:
    by_kind: dict[str, list[dict]] = {}
    for row in rows:
        by_kind.setdefault(row["event_type"], []).append(row)
    for kind, count in _REQUIRED_EVENTS:
        _require(len(by_kind.get(kind, [])) == count,
                 f"Expected {count} {kind} observation(s).")
    _require(len(by_kind) == len(_REQUIRED_EVENTS), "The trace contains unsupported or conflicting observations.")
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

    pub = attempt["details"]
    _require(pub.keys() == {"event_id", "operation_id", "attempt_id", "destination"}
             and all(_matches(_ID, pub.get(key)) for key in ("event_id", "operation_id", "attempt_id"))
             and pub["destination"] == f"retry-lab-{manifest['run_id']}"
             and confirm["details"] == {**pub, "status": "confirmed"},
             "The routed confirmation does not match the only publisher attempt.")
    event = {key: pub[key] for key in ("event_id", "operation_id")}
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
        _require(isinstance(row["details"].get("result"), dict) and isinstance(row["details"].get("disposition"), str),
                 "A recorded delivery result is missing.")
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

    if scenario == "inventory":
        effect_ok, payload, original_id, recovered_id = _inventory(before, after, mode, event["operation_id"])
    else:
        effect_ok, payload, original_id, recovered_id = _scheduling(before, after, event["operation_id"])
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

    # PostgreSQL normalizes booking timestamps. The captured delivery digests
    # establish byte identity, while this projection compares semantic inputs.
    Envelope(run_id=manifest["run_id"], scenario=scenario, operation_type=operation_type,
             payload=payload, **event)
    valid = (
        receipts == [expected_receipts, expected_receipts] and stored == [expected_stored, expected_stored]
        and _same_fields({"result": original_result, "disposition": "applied"}, results[0])
        and _same_fields({"result": recovered_result,
                          "disposition": "applied" if mode == "naive" else "replayed"}, results[1])
    )
    return valid, payload


def read_comparison(path: Path) -> dict:
    """Read a v1 replay bundle without opening service connections."""
    report = {"status": "incomplete", "view": "recorded_replay",
              "scenario": None, "comparison_id": None, "source_scope": "diagnostic",
              "reasons": [], "legs": {}}
    try:
        target = path.expanduser()
        index_path = target / "comparison.json" if target.is_dir() else target
        root = index_path.parent.resolve(strict=True)
        index = _object(_read_regular(root / index_path.name))
        _require(type(index.get("schema_version")) is int and index["schema_version"] == 1
                 and index.get("scenario") in tuple(_SCENARIOS)
                 and _matches(_ID, index.get("comparison_id")) and index.get("status") in _STATUSES,
                 "The comparison index version, identity or status is invalid.")
        report.update(scenario=index["scenario"], comparison_id=index["comparison_id"])
        _artifact(root, index.get("report"), "recorded report")
        legs = index.get("legs")
        _require(isinstance(legs, dict) and set(legs) <= set(_MODES),
                 "The index does not contain valid comparison legs.")
    except (OSError, RuntimeError, _InvalidEvidence) as error:
        report["reasons"].append(str(error) if isinstance(error, _InvalidEvidence)
                                 else "The comparison directory is unavailable.")
        return report

    manifests, identities, payloads, incomplete, failed = [], [], [], [], []
    for mode in _MODES:
        try:
            leg = legs.get(mode)
            _require(isinstance(leg, dict), "The comparison leg is missing.")
            manifest, rows = _load_trace(index, leg, mode, root)
            manifests.append(manifest)
            report["legs"][mode] = {
                "run_id": manifest["run_id"], "trace": leg["trace"]["path"],
                "readback_refs": manifest.get("readback_refs"),
            }
            event, readbacks, results = _causal_evidence(rows, manifest)
            identities.append(event)
            valid, payload = _verify_effect(manifest, event, readbacks, results)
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
        original, recovered = manifests
        if original["run_id"] == recovered["run_id"] or any(
            original["started"][key] != recovered["started"][key] for key in ("fixture_sha256", "fault")
        ):
            incomplete.append("Comparison legs do not have distinct runs with the same fixture and failure window.")
        sources = [manifest["started"].get("source") for manifest in manifests]
        if all(isinstance(source, dict) and source.get("working_tree") == "clean"
               and _matches(_REVISION, source.get("revision"))
               for source in sources) and sources[0] == sources[1]:
            report["source_scope"] = "committed"
    if not incomplete and (index["status"] == "incomplete"
                           or (index["status"] == "failed" and not failed)):
        incomplete.append("The recorded comparison status is inconsistent with its observations.")
    report["status"] = "incomplete" if incomplete else "failed" if failed else "verified"
    report["reasons"] = incomplete + failed
    return report

"""Write and check v2 broker comparison artifacts without opening services."""

from contextlib import ExitStack
from datetime import UTC, datetime
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile, TemporaryDirectory
from typing import Callable

from .contracts import ContractError, Envelope, RunReport, SCHEDULING_STATE_LISTS


BROKERS = ("rabbitmq", "jetstream")
MODES = ("naive", "protected")
SCENARIOS = ("inventory", "scheduling")
SLOTS = frozenset((broker, mode) for broker in BROKERS for mode in MODES)
FAULT = "postcommit-preack"
SOURCE_CHANGED = "The checkout source changed during the comparison. Preserve the evidence and use a fresh reviewed checkout."
FIXTURE_SOURCE_UNVERIFIED = (
    "The loaded inventory fixture could not be verified against the recorded revision. "
    "Preserve the evidence and use a fresh reviewed checkout."
)
SCHEDULING_FIXTURE_SOURCE_UNVERIFIED = (
    "The loaded scheduling fixture could not be verified against the recorded revision. "
    "Preserve the evidence and use a fresh reviewed checkout."
)
VERDICT_REASONS = {
    "verified": None,
    "failed": "One or more trials contradict the expected results.",
    "incomplete": "One or more trials lack required or matching evidence.",
}

_MAX_ARTIFACT_BYTES = 1 << 20
_RUN_STATUSES = ("verified", "failed", "incomplete")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}")
_PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
_SHA = re.compile(r"[0-9a-f]{64}")
_REVISION = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_VERSION = re.compile(r"[0-9][0-9A-Za-z.+_-]{0,63}")
_PATH_COMPONENT = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_SUBJECT_PART = re.compile(r"[A-Za-z0-9_-]{1,96}")

_INDEX_FIELDS = {
    "schema_version", "scenario", "comparison_id", "fault", "fixture_sha256",
    "source", "source_scope", "status", "reason", "report", "slots",
}
_SLOT_FIELDS = {"status", "reason", "run_id", "destination", "manifest", "trace", "gaps", "contradictions"}
_MANIFEST_FIELDS = {
    "schema_version", "comparison_id", "run_id", "scenario", "broker", "mode",
    "destination", "status", "reason", "trace", "readback_refs", "started",
}
_RUN_ATTRIBUTION = ("schema_version", "comparison_id", "run_id", "scenario", "broker", "mode")
_ROW_FIELDS = {*_RUN_ATTRIBUTION, "seq", "observed_at_utc", "elapsed_ms", "event_type", "details"}
_START_FIELDS = {
    "namespace", "source", "fixture_sha256", "fault", "destination", "seed", "request",
    "invocation", "dependencies", "images", "deadlines_seconds",
}
_MESSAGE_IDS = {"event_id", "operation_id"}
_WORKER_MESSAGE = _MESSAGE_IDS | {"worker_id"}
_PUBLISH = _MESSAGE_IDS | {"attempt_id", "destination"}
_EVENT_FIELDS = {
    "run_started": (_START_FIELDS, set()),
    "run_finished": ({"status", "reason"}, {"phase", "deadline_exceeded", "source_after"}),
    "publish_attempted": (_PUBLISH, set()),
    "publish_confirmed": (_PUBLISH | {"status", "native"}, set()),
    "publish_failed": (_PUBLISH | {"status"}, {"error_type", "native"}),
    "worker_ready": ({"worker_id"}, set()),
    "worker_exited": ({"worker_id", "exit_code", "forced"}, set()),
    "worker_error": ({"worker_id", "error_type"}, set()),
    "delivery_received": (_WORKER_MESSAGE | {"body_sha256", "native"}, {"channel_tag", "redelivered"}),
    "commit_observed": (_WORKER_MESSAGE | {"boundary"}, set()),
    "checkpoint_observed": (_WORKER_MESSAGE | {"name", "preceding"}, set()),
    "delivery_result": (_WORKER_MESSAGE | {"result", "disposition"}, set()),
    "ack_attempted": (_WORKER_MESSAGE, {"broker_receipt"}),
    "ack_receipt": (_WORKER_MESSAGE | {"broker_receipt"}, set()),
    "terminal_reject_attempted": (_WORKER_MESSAGE, set()),
    "readback_observed": ({"phase", "namespace", "provenance", "state"}, set()),
}
_ID_FIELDS = {*_WORKER_MESSAGE, "attempt_id", "error_type", "boundary", "name", "preceding", "disposition"}


class EvidenceError(ValueError):
    """The evidence is unavailable or structurally invalid."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise EvidenceError(reason)


def _fields(obj, required, optional=()) -> bool:
    return isinstance(obj, dict) and required <= obj.keys() <= required.union(optional)


def _matches(pattern, value) -> bool:
    return isinstance(value, str) and bool(pattern.fullmatch(value))


def _identifier(value) -> bool:
    return _matches(_ID, value)


def _bounded_text(value) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 512 and value.isprintable()


def _explanations(values) -> bool:
    return isinstance(values, list) and len(values) <= 32 and all(_bounded_text(value) for value in values)


def _positive_int(value) -> bool:
    return type(value) is int and value > 0


def _unique_object(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "An evidence JSON object has duplicate fields.")
    return result


def _finite_number(value):
    number = float(value)
    _require(isfinite(number), "An evidence JSON number is non-finite.")
    return number


def _object(raw: bytes) -> dict:
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                         parse_float=_finite_number, parse_constant=_finite_number)
    except EvidenceError:
        raise
    except (ValueError, RecursionError):
        raise EvidenceError("An evidence JSON object is unreadable.") from None
    _require(isinstance(obj, dict), "An evidence JSON object is required.")
    return obj


def _path_parts(name) -> list[str]:
    _require(isinstance(name, str) and 0 < len(name) <= 512, "An evidence path is missing or invalid.")
    parts = name.split("/")
    _require(all(part not in (".", "..") and _matches(_PATH_COMPONENT, part) for part in parts),
             "An evidence path is unsafe.")
    return parts


def _read_regular(root: Path, name: str) -> bytes:
    parts = _path_parts(name)
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        with ExitStack() as stack:
            directory = os.open(root, directory_flags)
            stack.callback(os.close, directory)
            for part in parts[:-1]:
                directory = os.open(part, directory_flags, dir_fd=directory)
                stack.callback(os.close, directory)
            descriptor = os.open(parts[-1], file_flags, dir_fd=directory)
            with os.fdopen(descriptor, "rb") as stream:
                info = os.fstat(stream.fileno())
                _require(stat.S_ISREG(info.st_mode), "An evidence artifact is not a regular file.")
                _require(info.st_size <= _MAX_ARTIFACT_BYTES, "An evidence artifact is oversized.")
                raw = stream.read(_MAX_ARTIFACT_BYTES + 1)
                _require(len(raw) <= _MAX_ARTIFACT_BYTES, "An evidence artifact is oversized.")
                return raw
    except OSError:
        raise EvidenceError("An evidence artifact is unavailable or unsafe.") from None


def read_artifact(root: Path, ref: dict) -> bytes:
    """Read a bounded regular artifact relative to the bundle and check its digest."""
    _require(_fields(ref, {"path", "sha256"}) and _matches(_SHA, ref["sha256"]),
             "An evidence artifact digest reference is missing or invalid.")
    raw = _read_regular(root, ref["path"])
    _require(sha256(raw).hexdigest() == ref["sha256"], "An evidence artifact digest does not match.")
    return raw


def _source(value) -> bool:
    if not _fields(value, {"revision", "working_tree"}):
        return False
    state, revision = value["working_tree"], value["revision"]
    return ((state == "unknown" and revision is None)
            or (state in ("clean", "dirty") and _matches(_REVISION, revision)))


def _destination(broker: str, value) -> bool:
    if broker == "rabbitmq":
        return _fields(value, {"queue"}) and _identifier(value["queue"])
    return (
        _fields(value, {"subject", "stream", "consumer"})
        and _identifier(value["stream"]) and _identifier(value["consumer"])
        and isinstance(value["subject"], str) and 0 < len(value["subject"]) <= 192
        and all(_matches(_SUBJECT_PART, part) for part in value["subject"].split("."))
    )


def _valid_image(name: str, value) -> bool:
    reference = re.compile(rf"docker\.io/library/{name}:[A-Za-z0-9_][A-Za-z0-9._-]{{0,127}}@sha256:[0-9a-f]{{64}}")
    return (
        _fields(value, {"reference", "image_id", "platform"})
        and _matches(reference, value["reference"])
        and _matches(re.compile(r"sha256:[0-9a-f]{64}"), value["image_id"])
        and _matches(re.compile(r"[a-z0-9]+/[a-z0-9_]+(?:/[a-z0-9_]+)?"), value["platform"])
    )


def _validate_start(details: dict, manifest: dict) -> None:
    broker, mode = manifest["broker"], manifest["mode"]
    _require(details["namespace"] == manifest["run_id"] and details["destination"] == manifest["destination"],
             "A trial start disagrees with its attributed run.")
    _require(_source(details["source"]) and _matches(_SHA, details["fixture_sha256"])
             and _identifier(details["fault"]), "The trial provenance is invalid.")
    seed, request = details["seed"], details["request"]
    if manifest["scenario"] == "scheduling":
        _require(seed == {} and _fields(request, _MESSAGE_IDS | {"operation_type", "payload"}),
                 "The scheduling trial seed or request is invalid.")
        try:
            Envelope(manifest["run_id"], "scheduling", **request).operation_semantics()
        except ContractError:
            raise EvidenceError("The scheduling trial request is invalid.") from None
    else:
        _validate_inventory_inputs(seed, request)

    _validate_runtime(details, manifest, broker, mode)


def _validate_inventory_inputs(seed, request) -> None:
    _require(_fields(seed, {"item_id", "stock"}) and _identifier(seed["item_id"])
             and type(seed["stock"]) is int and seed["stock"] >= 0,
             "The trial seed is invalid.")
    _require(_fields(request, _MESSAGE_IDS | {"operation_type", "payload"})
             and all(_identifier(request[key]) for key in _MESSAGE_IDS)
             and request["operation_type"] == "reserve_inventory"
             and _fields(request["payload"], {"item_id", "quantity"})
             and _identifier(request["payload"]["item_id"]) and _positive_int(request["payload"]["quantity"]),
             "The trial request is invalid.")

def _validate_runtime(details: dict, manifest: dict, broker: str, mode: str) -> None:
    invocation = details["invocation"]
    _require(_fields(invocation, {"command", "arguments"}) and invocation["command"] == "retry-lab compare-brokers",
             "The sanitized command is invalid.")
    args = invocation["arguments"]
    _require(_fields(args, {"project", "output"}, {"broker", "mode", "scenario"})
             and _matches(_PROJECT, args["project"]) and args["output"] == "<fresh-output>"
             and args.get("broker", broker) == broker and args.get("mode", mode) == mode
             and args.get("scenario", "inventory") == manifest["scenario"],
             "The sanitized trial arguments are invalid.")

    dependencies = details["dependencies"]
    package_names = {"aio-pika", "aiormq", "psycopg"}
    if broker == "jetstream":
        package_names.add("nats-py")
    _require(_fields(dependencies, {"python", "interpreter", "platform", "architecture", "packages", "uv_lock_sha256"})
             and _matches(_VERSION, dependencies["python"])
             and all(_identifier(dependencies[key]) for key in ("interpreter", "platform", "architecture"))
             and _matches(_SHA, dependencies["uv_lock_sha256"])
             and _fields(dependencies["packages"], package_names)
             and all(_matches(_VERSION, value) for value in dependencies["packages"].values()),
             "The trial dependency identity is invalid.")
    images = details["images"]
    required_image = "nats" if broker == "jetstream" else "rabbitmq"
    _require(_fields(images, {"postgres", required_image}, {"nats", "rabbitmq"})
             and all(_valid_image(name, value) for name, value in images.items()),
             "The trial service image identity is invalid.")
    deadlines = details["deadlines_seconds"]
    _require(isinstance(deadlines, dict) and bool(deadlines)
             and all(_identifier(key) and type(value) in (int, float) and 0 < value <= 3600
                     for key, value in deadlines.items()),
             "The trial deadline settings are invalid.")


def _result(value, scenario: str) -> bool:
    id_field = "appointment_id" if scenario == "scheduling" else "reservation_id"
    return (
        _fields(value, {"status"}, {id_field, "kind", "diagnostic_id"})
        and all(_identifier(field) for field in value.values())
    )


def _readback_state(value, scenario: str) -> bool:
    if scenario == "scheduling":
        if not (_fields(value, set(SCHEDULING_STATE_LISTS))
                and all(isinstance(value[key], list) for key in SCHEDULING_STATE_LISTS)):
            return False
        for row in value["appointments"]:
            if not _booking_row(row, {"appointment_id", "operation_id", "patient_id", "location_id"}):
                return False
        for row in value["allocations"]:
            if not (_booking_row(row, {"appointment_id", "resource_kind", "resource_id"})
                    and row["resource_kind"] in ("patient", "provider", "room", "equipment")):
                return False
    elif not (_fields(value, {"item_id", "stock", "reservations", "receipts", "results", "conflicts"})
            and _identifier(value["item_id"]) and type(value["stock"]) is int
            and all(isinstance(value[key], list) for key in ("reservations", "receipts", "results", "conflicts"))):
        return False
    for row in value.get("reservations", ()):
        if not (_fields(row, {"reservation_id", "item_id", "quantity", "operation_id"})
                and type(row["quantity"]) is int
                and all(_identifier(row[key]) for key in ("reservation_id", "item_id", "operation_id"))):
            return False
    return (
        all(_fields(row, _MESSAGE_IDS | {"logical_consumer_id", "operation_type"})
            and all(_identifier(field) for field in row.values()) for row in value["receipts"])
        and all(_fields(row, {"operation_type", "operation_id", "result"})
                and _identifier(row["operation_type"]) and _identifier(row["operation_id"])
                and _result(row["result"], scenario) for row in value["results"])
        and all(_fields(row, _MESSAGE_IDS | {"diagnostic_id", "run_id", "logical_consumer_id",
                                              "operation_type", "kind", "comparison_sha256"})
                and all(_matches(_SHA, field) if key == "comparison_sha256" else _identifier(field)
                        for key, field in row.items()) for row in value["conflicts"])
    )


def _booking_row(row, fields: set[str]) -> bool:
    return (
        _fields(row, fields | {"slot_start_utc"})
        and all(_identifier(row[key]) for key in fields)
        and _utc_timestamp(row["slot_start_utc"])
    )


def _native_delivery(broker: str, details: dict) -> bool:
    native = details["native"]
    if broker == "rabbitmq":
        return (
            _fields(native, {"channel_tag", "redelivered"})
            and _positive_int(native["channel_tag"]) and type(native["redelivered"]) is bool
            and ("channel_tag" not in details or type(details["channel_tag"]) is int
                 and details["channel_tag"] == native["channel_tag"])
            and ("redelivered" not in details or details["redelivered"] is native["redelivered"])
        )
    numbers = {"stream_sequence", "consumer_sequence", "delivery_count"}
    return (
        _fields(native, numbers | {"stream", "consumer"}) and not ({"channel_tag", "redelivered"} & details.keys())
        and _identifier(native["stream"]) and _identifier(native["consumer"])
        and all(_positive_int(native[key]) for key in numbers)
    )


def _native_publish(broker: str, native) -> bool:
    if broker == "rabbitmq":
        return _fields(native, {"routed"}) and type(native["routed"]) is bool
    return (
        _fields(native, {"stream", "stream_sequence"}, {"duplicate"})
        and _identifier(native["stream"]) and _positive_int(native["stream_sequence"])
        and type(native.get("duplicate", False)) is bool
    )


def _validate_event(event: str, details: dict, manifest: dict) -> None:
    required, optional = _EVENT_FIELDS[event]
    _require(_fields(details, required, optional)
             and all(_identifier(details[key]) for key in _ID_FIELDS & details.keys()),
             "An observation has missing or invalid typed detail fields.")
    broker = manifest["broker"]
    if event == "run_started":
        _validate_start(details, manifest)
    elif event == "run_finished":
        _require(details["status"] == manifest["status"] and details["reason"] == manifest["reason"]
                 and ("phase" not in details or _identifier(details["phase"])),
                 "The trial finish disagrees with its manifest.")
        if "deadline_exceeded" in details:
            _require(details["deadline_exceeded"] is True and details["status"] == "incomplete"
                     and "phase" in details and _bounded_text(details["reason"]),
                     "The deadline observation needs an incomplete finish and a named phase.")
        if "source_after" in details:
            _require(details["status"] == "incomplete" and _source(details["source_after"])
                     and details["source_after"] != manifest["started"]["source"],
                     "The observed checkout change is invalid or disagrees with the trial finish.")
    elif event.startswith("publish_"):
        _require(details["destination"] == manifest["destination"], "A publication is in the wrong trial context.")
        if event == "publish_confirmed":
            _require(details["status"] == "confirmed" and _native_publish(broker, details["native"]),
                     "The native publication receipt has invalid types.")
        elif event == "publish_failed":
            _require(details["status"] in ("unknown", "nacked", "returned", "rejected", "duplicate")
                     and ("native" not in details or _native_publish(broker, details["native"])),
                     "The failed publication has invalid types.")
    elif event == "delivery_received":
        _require(_matches(_SHA, details["body_sha256"]) and _native_delivery(broker, details),
                 "The delivery digest or native observation has invalid types.")
    elif event == "delivery_result":
        _require(_result(details["result"], manifest["scenario"]), "The application result has invalid types.")
    elif event == "worker_exited":
        _require(type(details["exit_code"]) is int and type(details["forced"]) is bool,
                 "The recorded process exit has invalid types.")
    elif event == "ack_attempted":
        _require(details.get("broker_receipt", "unknown") == "unknown",
                 "An acknowledgment attempt cannot represent a broker receipt.")
    elif event == "ack_receipt":
        _require(details["broker_receipt"] in ("confirmed", "unknown"),
                 "The separately observed acknowledgment receipt is invalid.")
    elif event == "readback_observed":
        _require(details["namespace"] == manifest["run_id"]
                 and details["phase"] in ("initial", "at_checkpoint", "after_recovery")
                 and details["provenance"] == "independent_postgresql"
                 and _readback_state(details["state"], manifest["scenario"]),
                 "An independent readback is invalid or attributed to the wrong trial.")


def _utc_timestamp(value) -> bool:
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)", value
    ):
        return False
    try:
        return datetime.fromisoformat(value).tzinfo == UTC
    except ValueError:
        return False


def _validate_trace(manifest: dict, rows: list[dict], *, live: bool = False) -> None:
    attribution = {key: manifest[key] for key in _RUN_ATTRIBUTION}
    previous_elapsed = 0
    readback_refs = []
    for number, row in enumerate(rows, start=1):
        _require(_fields(row, _ROW_FIELDS) and all(row[key] == value for key, value in attribution.items())
                 and type(row["schema_version"]) is int and type(row["seq"]) is int and row["seq"] == number
                 and type(row["elapsed_ms"]) is int and row["elapsed_ms"] >= previous_elapsed
                 and _utc_timestamp(row["observed_at_utc"]), "An observation has invalid run attribution or ordering.")
        previous_elapsed = row["elapsed_ms"]
        event = row["event_type"]
        _require(isinstance(event, str) and event in _EVENT_FIELDS, "An observation event type is unsupported.")
        _validate_event(event, row["details"], manifest)
        if event == "readback_observed":
            readback_refs.append(number)
    _require(bool(rows) and rows[0]["event_type"] == "run_started"
             and rows[0]["details"] == manifest["started"], "The trial trace lacks its attributed start.")
    finishes = [row for row in rows if row["event_type"] == "run_finished"]
    _require(not finishes if live else finishes == [rows[-1]],
             "The trial trace has a missing or unexpected recorded finish.")
    _require(all(type(ref) is int for ref in manifest["readback_refs"]) and manifest["readback_refs"] == readback_refs,
             "The trial readback references do not match its trace.")


def validate_broker_trace(manifest: dict, rows, *, live: bool = False) -> None:
    """Check the same structural attribution for live and recorded observations."""
    _require(_fields(manifest, _MANIFEST_FIELDS - {"trace"}, {"trace"})
             and type(manifest["schema_version"]) is int and manifest["schema_version"] == 2
             and manifest["broker"] in BROKERS and manifest["mode"] in MODES
             and manifest["scenario"] in SCENARIOS and _identifier(manifest["comparison_id"])
             and _identifier(manifest["run_id"]) and _destination(manifest["broker"], manifest["destination"])
             and manifest["status"] in _RUN_STATUSES and isinstance(manifest["started"], dict)
             and (manifest["reason"] is None or _bounded_text(manifest["reason"]))
             and isinstance(manifest["readback_refs"], list), "The trial manifest identity is invalid.")
    _validate_trace(manifest, rows, live=live)


def _validate_index(index: dict, *, isolate_slots: bool = False) -> dict[tuple[str, str], str]:
    _require(_fields(index, _INDEX_FIELDS, {"source_after"}) and type(index["schema_version"]) is int
             and index["schema_version"] == 2 and index["scenario"] in SCENARIOS
             and _identifier(index["comparison_id"]) and index["fault"] == FAULT
             and _matches(_SHA, index["fixture_sha256"]) and _source(index["source"])
             and index["source_scope"] in ("committed", "diagnostic")
             and index["status"] in _RUN_STATUSES
             and (index["reason"] is None or _bounded_text(index["reason"])),
             "The comparison index identity is invalid.")
    if "source_after" in index:
        _require(_source(index["source_after"]) and index["source_after"] != index["source"]
                 and index["status"] == "incomplete" and index["source_scope"] == "diagnostic",
                 "The observed checkout change disagrees with the comparison index.")
    slots = index["slots"]
    _require(_fields(slots, set(BROKERS)) and all(_fields(slots[broker], set(MODES)) for broker in BROKERS),
             "The comparison must contain exactly four broker and mode slots.")
    issues = {}
    claims = {}

    for broker in BROKERS:
        for mode in MODES:
            key = broker, mode
            slot = slots[broker][mode]
            try:
                _validate_slot(slot, broker)
            except EvidenceError as error:
                issues[key] = str(error)
            # A malformed summary can still claim an identity that makes another slot ambiguous.
            for identity in _slot_identity_claims(slot, broker):
                claims.setdefault(identity, []).append(key)

    for owners in claims.values():
        if len(owners) > 1:
            for key in owners:
                issues.setdefault(key, "Comparison slots reuse a run ID or broker destination.")
    if issues and (not isolate_slots or index["scenario"] != "scheduling"):
        raise EvidenceError(next(iter(issues.values())))
    return issues


def _validate_slot(slot, broker: str) -> None:
    _require(_fields(slot, _SLOT_FIELDS, {"incomplete_phase"})
             and _explanations(slot["gaps"]) and _explanations(slot["contradictions"])
             and ("incomplete_phase" not in slot or slot["status"] == "incomplete"
                  and _identifier(slot["incomplete_phase"])),
             "A comparison slot has invalid fields.")
    if slot["status"] == "unstarted":
        _require(all(slot[key] is None for key in ("run_id", "destination", "manifest", "trace"))
                 and _bounded_text(slot["reason"]) and slot["reason"] in slot["gaps"]
                 and not slot["contradictions"], "An unstarted trial needs an explicit gap and no run reference.")
    else:
        _require(slot["status"] in _RUN_STATUSES and _identifier(slot["run_id"])
                 and _destination(broker, slot["destination"])
                 and (slot["reason"] is None or _bounded_text(slot["reason"])),
                 "A started trial has invalid identity or status.")


def _slot_identity_claims(slot, broker: str):
    if not isinstance(slot, dict):
        return
    run_id = slot.get("run_id")
    if _identifier(run_id):
        yield ("run_id", run_id)
    destination = slot.get("destination")
    if isinstance(destination, dict):
        parts = ("queue",) if broker == "rabbitmq" else ("stream", "subject")
        for part in parts:
            name = destination.get(part)
            if isinstance(name, str):
                yield (broker, part, name)


def read_evidence_index(root: Path, name: str = "comparison.json") -> dict:
    """Read a bounded index before selecting a supported evidence version."""
    return _object(_read_regular(root, name))


def validate_broker_index(index: dict) -> None:
    """Validate v2 matrix attribution independently of any referenced bytes."""
    _validate_index(index)


def replay_index_slot_issues(index: dict) -> dict[tuple[str, str], str]:
    """Validate the comparison index and identify any isolated scheduling slot errors."""
    return _validate_index(index, isolate_slots=True)


def read_broker_report(root: Path, index: dict) -> bytes:
    """Check the report reference without treating it as verification input."""
    _require(isinstance(index["report"], dict) and index["report"].get("path") == "report.md",
             "The comparison report path is invalid.")
    return read_artifact(root, index["report"])


def load_broker_index(root: Path) -> dict:
    """Load matrix metadata and the report reference before attributing a trial."""
    index = read_evidence_index(root)
    validate_broker_index(index)
    read_broker_report(root, index)
    return index


def load_broker_trial(root: Path, index: dict, broker: str, mode: str) -> tuple[dict, list[dict]] | None:
    """Validate a selected trial without requiring the other slots' artifacts."""
    issues = _validate_index(index, isolate_slots=True)
    key = broker, mode
    _require(key in SLOTS, "An evidence slot is unknown.")
    if key in issues:
        raise EvidenceError(issues[key])
    slot = index["slots"][broker][mode]
    if slot["status"] == "unstarted":
        return None
    base = f"trials/{broker}/{mode}"
    for key, path in (("manifest", f"{base}.manifest.json"), ("trace", f"{base}.jsonl")):
        ref = slot[key]
        _require(isinstance(ref, dict) and ref.get("path") == path, "A trial artifact path is invalid.")
    manifest = _object(read_artifact(root, slot["manifest"]))
    _require(_fields(manifest, _MANIFEST_FIELDS)
             and type(manifest["schema_version"]) is int and manifest["schema_version"] == 2
             and manifest["comparison_id"] == index["comparison_id"] and manifest["scenario"] == index["scenario"]
             and manifest["broker"] == broker and manifest["mode"] == mode
             and all(manifest[key] == slot[key] for key in ("run_id", "destination", "status", "reason", "trace"))
             and isinstance(manifest["readback_refs"], list), "A trial manifest does not match its slot.")
    raw = read_artifact(root, slot["trace"])
    _require(raw.endswith(b"\n"), "The observation stream is truncated.")
    rows = [_object(line) for line in raw.splitlines()]
    _validate_trace(manifest, rows)
    return manifest, rows


def _json_bytes(data: dict) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def _reference(name: str, data: bytes) -> dict:
    _require(len(data) <= _MAX_ARTIFACT_BYTES, "An evidence artifact is oversized.")
    return {"path": name, "sha256": sha256(data).hexdigest()}


def _write_artifact(root: Path, name: str, data: bytes) -> None:
    with (root / name).open("xb") as stream:
        stream.write(data)


def _finalize_index(
    root: Path, data: bytes, before_publish: Callable[[], bytes | None],
) -> None:
    # Check after writing the staged index and before making it visible.
    with NamedTemporaryFile(prefix=".comparison-", dir=root) as pending:
        pending.write(data)
        pending.flush()
        os.fsync(pending.fileno())
        updated = before_publish()
        if updated is not None:
            pending.seek(0)
            pending.write(updated)
            pending.truncate()
            pending.flush()
            os.fsync(pending.fileno())
        os.link(pending.name, root / "comparison.json")


def render_broker_report(index: dict, summary: dict, *, include_application_results: bool = True) -> bytes:
    """Render the checked proof and retain links to the underlying trace rows."""
    scheduling = index["scenario"] == "scheduling"
    title = "Retry Lab scheduling broker comparison" if scheduling else "Retry Lab broker comparison"
    lines = [f"# {title}", "", f"Verdict · {summary['status']}", ""]
    if scheduling:
        lines.extend((f"Failure boundary · `{index['fault']}`", "",
                      f"Fixture SHA-256 · `{index['fixture_sha256']}`", ""))
    lines.extend(f"- {gap}" for gap in summary["gaps"])
    if summary["gaps"]:
        lines.append("")
    for broker in BROKERS:
        for mode in MODES:
            slot = index["slots"][broker][mode]
            verified = summary["slots"][broker][mode]
            lines.extend((f"## {broker} · {mode}", "", f"Status · {verified['status']}", ""))
            if slot["manifest"]:
                lines.extend((f"[Manifest]({slot['manifest']['path']}) · [Trace]({slot['trace']['path']})", ""))
            proof = verified["proof"]
            if scheduling and "request" in proof:
                intent = proof["request"]["canonical_intent"]
                payload = intent["payload"]
                resources = ", ".join(payload[f"{kind}_id"] for kind in ("patient", "provider", "room", "equipment"))
                lines.append(f"- Booking intent `{intent['operation_id']}` at `{payload['slot_start_utc']}` "
                             f"in `{payload['location_id']}` with resources {resources}.")
            publication = proof["publication"]
            if publication:
                lines.append(f"- Publisher attempt at observation {publication['attempt_seq']}. "
                             f"Broker acceptance at observation {publication['acceptance_seq']}.")
            for number, delivery in enumerate(proof["deliveries"], start=1):
                native = delivery["native"]
                if broker == "rabbitmq":
                    detail = f"channel tag {native['channel_tag']}, redelivered {str(native['redelivered']).lower()}"
                else:
                    detail = (f"stream sequence {native['stream_sequence']}, consumer sequence "
                              f"{native['consumer_sequence']}, delivery count {native['delivery_count']}")
                lines.append(f"- Delivery {number} at observation {delivery['seq']} ({detail}).")
            checkpoint = proof["checkpoint"]
            if checkpoint:
                lines.append(f"- Postcommit checkpoint at observation {checkpoint['seq']}.")
            worker_exit = proof["worker_exit"]
            if worker_exit:
                lines.append(f"- Original worker exit at observation {worker_exit['seq']}.")
            for phase, readback in proof["readbacks"].items():
                if scheduling:
                    effects = (f"{len(readback['appointments'])} appointment records and "
                               f"{len(readback['allocations'])} resource allocation records.")
                    for appointment in readback["appointments"]:
                        record_id = appointment["appointment_id"]
                        assigned = [f"{row['resource_kind']} {row['resource_id']}" for row in readback["allocations"]
                                    if row["appointment_id"] == record_id]
                        effects += f" Appointment `{record_id}`."
                        if assigned:
                            effects += f" Allocations {', '.join(assigned)}."
                else:
                    effects = f"Stock {readback['stock']} with {len(readback['reservations'])} reservation records."
                lines.append(f"- Independent {phase.replace('_', ' ')} readback at observation {readback['seq']}. "
                             f"{effects}")
            applications = proof["application_results"] if include_application_results else ()
            for application in applications:
                outcome = application["result"]
                detail = f"{application['disposition']}, {outcome['status']}"
                if "reservation_id" in outcome:
                    detail += f", reservation `{outcome['reservation_id']}`"
                if "appointment_id" in outcome:
                    detail += f", appointment `{outcome['appointment_id']}`"
                lines.append(f"- Application result at observation {application['seq']} ({detail}).")
            acknowledgment = proof["acknowledgment"]
            if acknowledgment:
                attempt_seq = acknowledgment["attempt_seq"]
                line = (f"- Replacement acknowledgment attempt at observation {attempt_seq}."
                        if attempt_seq is not None else "- Replacement acknowledgment attempt missing.")
                if acknowledgment["receipt_seq"] is not None:
                    line += (f" Broker receipt {acknowledgment['receipt']} at observation "
                             f"{acknowledgment['receipt_seq']}.")
                else:
                    line += " Broker receipt unknown."
                lines.append(line)
            lines.extend(f"- {issue}" for issue in verified["contradictions"])
            if verified["committed_effect"] == "unknown":
                lines.append("- Final committed effect unknown.")
            lines.append("")
    return ("\n".join(lines) + "\n").encode("utf-8")


def broker_source_scope(index: dict, trials: dict) -> str:
    source = index["source"]
    if "source_after" not in index and trials and source["working_tree"] == "clean" and all(
        manifest["started"]["source"] == source and "source_after" not in rows[-1]["details"]
        for manifest, rows in trials.values()
    ):
        return "committed"
    return "diagnostic"


def write_broker_comparison(
    root: Path, comparison_id: str, reports: list[RunReport], *,
    fixture_sha256: str, source: dict, scenario: str = "inventory", unstarted: dict[tuple[str, str], str] | None = None,
    source_after: dict | None = None, check_source: Callable[[], dict] | None = None,
) -> dict:
    """Export the matched verdict and the original v2 observations."""
    from .report import verify_broker_comparison

    index = {
        "schema_version": 2, "scenario": scenario, "comparison_id": comparison_id, "fault": FAULT,
        "fixture_sha256": fixture_sha256, "source": source, "source_scope": "diagnostic",
        "status": "incomplete", "reason": None, "report": {}, "slots": {broker: {} for broker in BROKERS},
    }
    if source_after is not None:
        index["source_after"] = source_after
    artifacts = {}
    trials = {}
    for report in reports:
        spec = report.spec
        broker, mode = spec.transport, spec.mode.value
        _require((broker, mode) in SLOTS and mode not in index["slots"][broker],
                 "A broker and mode slot was supplied more than once or is unknown.")
        _require(spec.comparison_id == comparison_id and spec.scenario == scenario and spec.fault == FAULT,
                 "A trial does not belong to this comparison.")
        rows = list(report.observations)
        start = rows[0].get("details") if rows else None
        _require(isinstance(start, dict) and start.get("destination") == spec.broker_destination,
                 "A trial lacks its run-scoped broker destination.")
        base = f"trials/{broker}/{mode}"
        trace_data = b"".join((json.dumps(row, sort_keys=True, allow_nan=False) + "\n").encode() for row in rows)
        trace_ref = _reference(f"{base}.jsonl", trace_data)
        manifest = {
            "schema_version": 2, "comparison_id": comparison_id, "run_id": spec.run_id, "scenario": scenario,
            "broker": broker, "mode": mode, "destination": start["destination"], "status": report.status.value,
            "reason": report.reason, "trace": trace_ref, "readback_refs": list(report.readback_refs), "started": start,
        }
        _validate_trace(manifest, rows)
        manifest_data = _json_bytes(manifest)
        manifest_ref = _reference(f"{base}.manifest.json", manifest_data)
        reason = [report.reason] if report.reason else []
        index["slots"][broker][mode] = {
            "run_id": spec.run_id, "destination": start["destination"], "status": manifest["status"],
            "reason": report.reason, "manifest": manifest_ref, "trace": trace_ref,
            "gaps": reason if report.status == "incomplete" else [],
            "contradictions": reason if report.status == "failed" else [],
        }
        artifacts[trace_ref["path"]] = trace_data
        artifacts[manifest_ref["path"]] = manifest_data
        trials[broker, mode] = (manifest, rows)

    for (broker, mode), reason in (unstarted or {}).items():
        _require((broker, mode) in SLOTS and mode not in index["slots"][broker],
                 "An unstarted slot conflicts with another trial.")
        index["slots"][broker][mode] = {
            "run_id": None, "destination": None, "status": "unstarted", "reason": reason,
            "manifest": None, "trace": None, "gaps": [reason], "contradictions": [],
        }
    _validate_index(index)
    summary = verify_broker_comparison(index, trials)
    for broker in BROKERS:
        for mode in MODES:
            slot, checked = index["slots"][broker][mode], summary["slots"][broker][mode]
            slot["gaps"] = checked["gaps"]
            slot["contradictions"] = checked["contradictions"]
            if "incomplete_phase" in checked:
                slot["incomplete_phase"] = checked["incomplete_phase"]
            if slot["status"] != checked["status"]:
                gap = f"The recorded {broker} {mode} trial verdict disagrees with its observations."
                slot["gaps"].append(gap)
                summary["gaps"].append(gap)
                summary["status"] = "incomplete"
    def prepare_publication() -> tuple[bytes, bytes]:
        index["status"] = summary["status"]
        index["reason"] = VERDICT_REASONS[index["status"]]
        index["source_scope"] = broker_source_scope(index, trials)
        report_data = render_broker_report(index, summary)
        index["report"] = _reference("report.md", report_data)
        index_data = _json_bytes(index)
        _require(len(index_data) <= _MAX_ARTIFACT_BYTES, "The comparison index is oversized.")
        return report_data, index_data

    def check_publication_source() -> bytes | None:
        if check_source is None or "source_after" in index:
            return None
        observed = check_source()
        if observed == source:
            return None
        index["source_after"] = observed
        summary["status"] = "incomplete"
        summary["gaps"].append(SOURCE_CHANGED)
        final_report, final_index = prepare_publication()
        _validate_index(index)
        # The initial index is still private. Update just the report in this new bundle.
        with TemporaryDirectory(prefix=".report-", dir=root) as scratch:
            staged = Path(scratch) / "report.md"
            staged.write_bytes(final_report)
            staged.replace(root / "report.md")
        return final_index

    report_data, index_data = prepare_publication()
    _require(root.is_dir() and not root.is_symlink() and not any(root.iterdir()),
             "The comparison export needs a newly claimed empty directory.")
    if artifacts:
        (root / "trials").mkdir(mode=0o700)
        for broker in BROKERS:
            if any(slot["run_id"] for slot in index["slots"][broker].values()):
                (root / "trials" / broker).mkdir(mode=0o700)
    for name, data in artifacts.items():
        _write_artifact(root, name, data)
    _write_artifact(root, "report.md", report_data)
    _finalize_index(root, index_data, check_publication_source)
    return index

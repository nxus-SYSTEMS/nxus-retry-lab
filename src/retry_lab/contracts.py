"""Versioned messages and boundaries shared by the retry lab."""

import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Protocol


JSONValue = (
    str | int | float | bool | None | list["JSONValue"]
    | tuple["JSONValue", ...] | Mapping[str, "JSONValue"]
)
_SCHEMA_VERSION = 1
_PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_ENVELOPE_FIELDS = frozenset({
    "schema_version", "run_id", "scenario", "event_id", "operation_id",
    "operation_type", "payload",
})
_OPERATIONS = {
    "inventory": "reserve_inventory",
    "scheduling": "book_appointment",
}
_PAYLOAD_IDS = {
    "inventory": ("item_id",),
    "scheduling": ("patient_id", "provider_id", "location_id", "room_id", "equipment_id"),
}
_PAYLOAD_VALUE = {"inventory": "quantity", "scheduling": "slot_start_utc"}


class ContractError(ValueError):
    """A message or input violates the retry-lab contract."""


class EnvironmentError(RuntimeError):
    """A safe diagnostic about project ownership, configuration, or Docker."""


class EnvironmentTimeout(EnvironmentError):
    """A bounded environment phase ended before confirmation."""


def validate_project_name(project: str) -> None:
    if not _PROJECT.fullmatch(project):
        raise EnvironmentError("Use a local project slug of 1–40 lowercase letters, digits, dashes, or underscores.")


class ProtectionMode(StrEnum):
    NAIVE = "naive"
    PROTECTED = "protected"


class Disposition(StrEnum):
    APPLIED = "applied"
    REPLAYED = "replayed"
    TERMINAL_REJECT = "terminal_reject"


class RunStatus(StrEnum):
    VERIFIED = "verified"
    FAILED = "failed"
    INCOMPLETE = "incomplete"


class PublishStatus(StrEnum):
    CONFIRMED = "confirmed"
    RETURNED = "returned"
    NACKED = "nacked"
    UNKNOWN = "unknown"


def _validate_id(name: str, value: JSONValue) -> None:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ContractError(f"invalid {name}")


def _unique_object(pairs: list[tuple[str, JSONValue]]) -> dict[str, JSONValue]:
    result = {}
    for name, value in pairs:
        if name in result:
            raise ContractError("duplicate JSON field")
        result[name] = value
    return result


def _freeze_object(values: Mapping[str, JSONValue]) -> Mapping[str, JSONValue]:
    if not isinstance(values, Mapping) or any(not isinstance(key, str) for key in values):
        raise ContractError("expected an object with string keys")
    return MappingProxyType({name: _freeze(value) for name, value in values.items()})


def _freeze(value: JSONValue) -> JSONValue:
    if isinstance(value, Mapping):
        return _freeze_object(value)
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, float) and not math.isfinite(value):
        raise ContractError("JSON numbers must be finite")
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ContractError("invalid JSON value")


def _wire_value(value: JSONValue) -> JSONValue:
    if isinstance(value, Mapping):
        return {name: _wire_value(item) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_wire_value(item) for item in value]
    return value


@dataclass(frozen=True)
class Envelope:
    run_id: str
    scenario: str
    event_id: str
    operation_id: str
    operation_type: str
    payload: Mapping[str, JSONValue]
    schema_version: int = _SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != _SCHEMA_VERSION:
            raise ContractError("unsupported envelope schema version")
        _validate_id("run_id", self.run_id)
        _validate_id("event_id", self.event_id)
        _validate_id("operation_id", self.operation_id)
        if not isinstance(self.scenario, str) or self.scenario not in _OPERATIONS:
            raise ContractError("unknown scenario")
        if self.operation_type != _OPERATIONS[self.scenario]:
            raise ContractError("operation type does not match scenario")

        payload_ids = _PAYLOAD_IDS[self.scenario]
        expected_fields = {*payload_ids, _PAYLOAD_VALUE[self.scenario]}
        if not isinstance(self.payload, Mapping) or self.payload.keys() != expected_fields:
            raise ContractError("payload fields do not match scenario")
        for name in payload_ids:
            _validate_id(name, self.payload[name])
        if self.scenario == "scheduling" and not isinstance(self.payload["slot_start_utc"], str):
            raise ContractError("slot_start_utc must be a string")
        object.__setattr__(self, "payload", _freeze_object(self.payload))

    @classmethod
    def from_bytes(
        cls,
        raw: bytes,
        expected_run: str | None = None,
        *,
        expected_scenario: str | None = None,
    ) -> "Envelope":
        try:
            fields = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
            if not isinstance(fields, dict) or fields.keys() != _ENVELOPE_FIELDS:
                raise ContractError("invalid envelope fields")
            envelope = cls(**fields)
        except ContractError:
            raise
        except (ValueError, RecursionError) as error:
            raise ContractError("invalid envelope JSON") from error

        if expected_run is not None and envelope.run_id != expected_run:
            raise ContractError("envelope does not belong to the run")
        if expected_scenario is not None and envelope.scenario != expected_scenario:
            raise ContractError("envelope does not belong to the scenario")
        return envelope

    def operation_semantics(self) -> dict[str, JSONValue]:
        """Project a validated request onto its operation intent within the run."""
        if self.scenario == "scheduling":
            from .scenarios import scheduling

            payload = scheduling.validate(self)
        else:
            from .scenarios import inventory

            inventory.validate(self)
            payload = _wire_value(self.payload)
        return {
            "operation_type": self.operation_type,
            "operation_id": self.operation_id,
            "payload": payload,
        }

    def to_bytes(self) -> bytes:
        fields = {name: _wire_value(getattr(self, name)) for name in _ENVELOPE_FIELDS}
        return json.dumps(fields, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


@dataclass(frozen=True)
class Outcome:
    result: Mapping[str, JSONValue]
    disposition: Disposition

    def __post_init__(self) -> None:
        object.__setattr__(self, "result", _freeze_object(self.result))


@dataclass(frozen=True)
class DeliveryMetadata:
    """Delivery coordinates scoped to the adapter's receiving channel."""

    delivery_tag: int
    redelivered: bool
    native: dict[str, JSONValue] = field(default_factory=dict)


@dataclass(frozen=True)
class Delivery:
    """Original body bytes and the metadata for this delivery attempt."""

    body: bytes
    metadata: DeliveryMetadata


@dataclass(frozen=True)
class PublishReceipt:
    attempt_id: str
    destination: str
    status: PublishStatus
    native: dict[str, JSONValue] = field(default_factory=dict)


class Transport(Protocol):
    """Explicit publish, receive and settlement for one run's destination."""

    async def publish(self, envelope: Envelope) -> PublishReceipt: ...
    async def receive(self) -> Delivery: ...
    async def ack(self, delivery: Delivery) -> None: ...
    async def reject(self, delivery: Delivery) -> None:
        """Request terminal settlement without requeue."""


@dataclass(frozen=True)
class RunSpec:
    project: str
    run_id: str
    scenario: str
    mode: ProtectionMode
    fault: str = "postcommit-preack"
    fixture: Path | None = None
    transport: str = "rabbitmq"
    comparison_id: str | None = None

    def validate_scope(self, *, broker_comparison: bool) -> None:
        """Keep the scheduling comparison on the same postcommit boundary on both brokers."""
        transport_allowed = self.transport == "rabbitmq" or (
            broker_comparison and self.transport == "jetstream"
        )
        fault_allowed = self.fault == "postcommit-preack" or (
            not broker_comparison and self.scenario == "inventory"
            and self.mode == ProtectionMode.PROTECTED and self.fault == "precommit-preack"
        )
        if self.scenario not in _OPERATIONS or not transport_allowed or not fault_allowed:
            raise ContractError("unsupported scenario, fault or transport")

    @property
    def destination(self) -> str:
        return f"retry-lab-{self.run_id}"


    @property
    def broker_destination(self) -> dict[str, str]:
        if self.transport == "jetstream":
            return jetstream_destination(self.destination)
        return {"queue": self.destination}


def jetstream_destination(name: str) -> dict[str, str]:
    """Coordinate the native publisher and the two durable consumer bindings."""
    return {"subject": name, "stream": name, "consumer": "retry-lab-worker"}


def matches_inventory_seed(state: dict, seed: dict) -> bool:
    """Verify an independently read fresh inventory namespace."""
    stock = state.get("stock")
    return (
        type(stock) is int and stock == seed.get("stock")
        and state.get("item_id") == seed.get("item_id")
        and all(state.get(key) == [] for key in ("reservations", "receipts", "results", "conflicts"))
    )


SCHEDULING_STATE_LISTS = ("appointments", "allocations", "receipts", "results", "conflicts")


def matches_scheduling_seed(state: dict, seed: dict) -> bool:
    """Verify the independent read of a freshly initialized booking scope."""
    return seed == {} and all(state.get(key) == [] for key in SCHEDULING_STATE_LISTS)


@dataclass(frozen=True)
class RunReport:
    spec: RunSpec
    status: RunStatus
    observations: tuple[Mapping[str, JSONValue], ...] = ()
    readback_refs: tuple[int, ...] = ()
    reason: str | None = None


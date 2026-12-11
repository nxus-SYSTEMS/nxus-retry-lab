"""PostgreSQL delivery transactions and independent committed readbacks."""

from collections.abc import Callable, Mapping
from hashlib import sha256
import json
from time import monotonic
from typing import cast
from uuid import uuid4

import psycopg
from psycopg import generators, waiting
from psycopg.conninfo import make_conninfo
from psycopg.errors import UniqueViolation, _WaitTimeout
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .contracts import ContractError, Disposition, Envelope, JSONValue, Outcome, ProtectionMode


_CONSUMER_ID = "retry-lab"
_SQL_LIMIT = 5.0
_BOOKING_RESOURCES = ("equipment", "patient", "provider", "room")
_SCHEMA = """
CREATE SCHEMA IF NOT EXISTS retry_lab;
CREATE TABLE IF NOT EXISTS retry_lab.runs (
    run_id text PRIMARY KEY,
    scenario text NOT NULL,
    mode text NOT NULL CHECK (mode IN ('naive', 'protected'))
);
-- Runs from older lab versions remain inspectable without assuming their original mode.
DO $mode_migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = 'retry_lab.runs'::regclass AND attname = 'mode' AND NOT attisdropped
    ) THEN
        ALTER TABLE retry_lab.runs ADD COLUMN mode text CHECK (mode IN ('naive', 'protected'));
    END IF;
END;
$mode_migration$;
CREATE TABLE IF NOT EXISTS retry_lab.stock (
    run_id text REFERENCES retry_lab.runs,
    item_id text,
    stock bigint NOT NULL CHECK (stock >= 0),
    PRIMARY KEY (run_id, item_id)
);
CREATE TABLE IF NOT EXISTS retry_lab.reservations (
    run_id text,
    reservation_id text,
    item_id text NOT NULL,
    quantity bigint NOT NULL CHECK (quantity > 0),
    operation_id text NOT NULL,
    PRIMARY KEY (run_id, reservation_id),
    FOREIGN KEY (run_id, item_id) REFERENCES retry_lab.stock
);
CREATE TABLE IF NOT EXISTS retry_lab.operation_results (
    run_id text REFERENCES retry_lab.runs,
    operation_type text,
    operation_id text,
    payload jsonb NOT NULL,
    result jsonb NOT NULL,
    PRIMARY KEY (run_id, operation_type, operation_id)
);
CREATE TABLE IF NOT EXISTS retry_lab.event_receipts (
    run_id text,
    logical_consumer_id text,
    event_id text,
    operation_type text NOT NULL,
    operation_id text NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (run_id, logical_consumer_id, event_id),
    FOREIGN KEY (run_id, operation_type, operation_id)
        REFERENCES retry_lab.operation_results DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE IF NOT EXISTS retry_lab.appointments (
    run_id text REFERENCES retry_lab.runs,
    appointment_id text,
    patient_id text NOT NULL,
    location_id text NOT NULL,
    slot_start_utc timestamptz NOT NULL,
    operation_id text NOT NULL,
    PRIMARY KEY (run_id, appointment_id)
);
CREATE TABLE IF NOT EXISTS retry_lab.allocations (
    run_id text,
    resource_kind text CHECK (resource_kind IN ('equipment', 'patient', 'provider', 'room')),
    resource_id text,
    slot_start_utc timestamptz,
    appointment_id text NOT NULL,
    CONSTRAINT allocation_capacity PRIMARY KEY (run_id, resource_kind, resource_id, slot_start_utc),
    FOREIGN KEY (run_id, appointment_id) REFERENCES retry_lab.appointments
);
"""


_CONFLICT_SCHEMA = """
CREATE TABLE IF NOT EXISTS retry_lab.delivery_conflicts (
    diagnostic_id text PRIMARY KEY,
    run_id text NOT NULL REFERENCES retry_lab.runs,
    logical_consumer_id text NOT NULL,
    event_id text NOT NULL,
    operation_type text NOT NULL,
    operation_id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('event', 'operation')),
    comparison_sha256 text NOT NULL
);
"""


class _IdentityConflict(Exception):
    def __init__(self, kind: str, accepted_operation: tuple[str, str]):
        super().__init__(kind)
        self.kind = kind
        self.accepted_operation = accepted_operation


def _sql_deadline(deadline: float | None, timeout: float = _SQL_LIMIT) -> float:
    limit = monotonic() + min(timeout, _SQL_LIMIT)
    return limit if deadline is None else min(limit, deadline)


def _remaining(deadline: float, operation: str) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError(f"PostgreSQL {operation} deadline expired.")
    return remaining


class _DeadlineConnection(psycopg.Connection):
    """Use the remaining deadline for every libpq wait, including commit."""

    def __init__(self, pgconn, deadline: float | None):
        super().__init__(pgconn, row_factory=dict_row)
        self._deadline = deadline

    def wait(self, gen, interval: float = 0.1, timeout: float | None = None):
        limit = _sql_deadline(self._deadline, _SQL_LIMIT if timeout is None else timeout)
        try:
            result = super().wait(gen, interval=interval, timeout=_remaining(limit, "query"))
            _remaining(limit, "query")
            return result
        except (_WaitTimeout, TimeoutError):
            # A timed-out wait can leave libpq mid-command. Do not block on rollback.
            self.close()
            raise TimeoutError("PostgreSQL query deadline expired.") from None


class Store:
    """Scope each run to its own rows in the owned database."""

    def __init__(self, dsn: str):
        self._dsn = dsn

    def _connect(self) -> psycopg.Connection:
        # An implicit transaction would turn an explicit transaction block into a savepoint.
        return psycopg.connect(
            self._dsn, autocommit=True, row_factory=dict_row, connect_timeout=5,
            options="-c lock_timeout=5000 -c statement_timeout=10000",
        )

    def _connect_with_deadline(self, deadline: float | None) -> _DeadlineConnection:
        limit = _sql_deadline(deadline)
        _remaining(limit, "connection")
        conninfo = make_conninfo(self._dsn, options="-c lock_timeout=5000 -c statement_timeout=10000")
        # Integer connect_timeout cannot represent the supervisor's fractional remainder.
        try:
            pgconn = waiting.wait_conn(
                generators.connect(conninfo), interval=0.1, timeout=_remaining(limit, "connection"),
            )
        except _WaitTimeout:
            raise TimeoutError("PostgreSQL connection deadline expired.") from None
        try:
            _remaining(limit, "connection")
            connection = _DeadlineConnection(pgconn, deadline)
            connection.autocommit = True
            return connection
        except BaseException:
            pgconn.finish()
            raise

    def initialize(
        self,
        run_id: str,
        scenario: str,
        seed: Mapping[str, JSONValue],
        *,
        mode: ProtectionMode,
        deadline: float | None = None,
    ) -> None:
        mode = ProtectionMode(mode)
        if not isinstance(seed, Mapping):
            raise ContractError("store seed must be an object")
        if scenario == "inventory":
            item_id = seed.get("item_id")
            stock = seed.get("stock")
            if seed.keys() != {"item_id", "stock"} or not isinstance(item_id, str) or not item_id:
                raise ContractError("inventory seed requires an item_id and stock")
            if type(stock) is not int or not 0 <= stock < 2**63:
                raise ContractError("seed stock must be a nonnegative bigint")
        elif scenario == "scheduling":
            if seed:
                raise ContractError("scheduling starts with an empty seed")
        else:
            raise ContractError("unsupported store scenario")
        with self._connect_with_deadline(deadline) as connection, connection.transaction():
            # IF NOT EXISTS alone does not arbitrate concurrent first-time schema creation.
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('retry_lab.schema'))")
            connection.execute(_SCHEMA + _CONFLICT_SCHEMA)
            connection.execute(
                "INSERT INTO retry_lab.runs (run_id, scenario, mode) VALUES (%s, %s, %s)",
                (run_id, scenario, mode.value),
            )
            if scenario == "inventory":
                connection.execute(
                    "INSERT INTO retry_lab.stock VALUES (%s, %s, %s)", (run_id, item_id, stock)
                )

    def apply_delivery(
        self,
        envelope: Envelope,
        mode: ProtectionMode,
        *,
        before_commit: Callable[[], None] | None = None,
    ) -> Outcome:
        semantics = envelope.operation_semantics()
        mode = ProtectionMode(mode)
        with self._connect() as connection:
            try:
                with connection.transaction():
                    connection.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                    self._require_run(connection, envelope.run_id, envelope.scenario, mode=mode)
                    if mode == ProtectionMode.PROTECTED:
                        outcome = self._apply_protected(connection, envelope, semantics)
                    else:
                        result = self._apply_business(connection, envelope, semantics)
                        outcome = Outcome(result, Disposition.APPLIED)
                    if before_commit is not None:
                        before_commit()
            except _IdentityConflict as conflict:
                # The delivery block has rolled back before recording the terminal diagnostic.
                return self._record_conflict(connection, envelope, conflict)
        return outcome

    @staticmethod
    def _require_run(
        connection: psycopg.Connection, run_id: str, scenario: str, *, mode: ProtectionMode | None = None,
    ) -> None:
        # The row projection also reads a pre-migration table where mode is absent.
        run = connection.execute(
            """SELECT to_jsonb(stored)->>'mode' AS mode FROM retry_lab.runs AS stored
                WHERE run_id = %s AND scenario = %s""",
            (run_id, scenario),
        ).fetchone()
        if run is None:
            raise ContractError("store run does not belong to the scenario")
        if mode is not None:
            if run["mode"] is None:
                raise ContractError("store run has no protection mode binding. Create a fresh run.")
            if run["mode"] != mode.value:
                raise ContractError("store run does not belong to the requested protection mode")

    def _apply_business(
        self, connection: psycopg.Connection, envelope: Envelope, semantics: Mapping[str, JSONValue]
    ) -> dict[str, str]:
        if envelope.scenario == "inventory":
            return self._reserve(connection, envelope)
        payload = cast(Mapping[str, JSONValue], semantics["payload"])
        return self._book(connection, envelope, payload)

    @staticmethod
    def _reserve(connection: psycopg.Connection, envelope: Envelope) -> dict[str, str]:
        item_id, quantity = envelope.payload["item_id"], envelope.payload["quantity"]
        changed = connection.execute(
            """UPDATE retry_lab.stock SET stock = stock - %s
                WHERE run_id = %s AND item_id = %s AND stock >= %s
                RETURNING stock""",
            (quantity, envelope.run_id, item_id, quantity),
        ).fetchone()
        if changed is None:
            return {"status": "insufficient_stock"}

        reservation_id = uuid4().hex
        connection.execute(
            """INSERT INTO retry_lab.reservations
                (run_id, reservation_id, item_id, quantity, operation_id) VALUES (%s, %s, %s, %s, %s)""",
            (envelope.run_id, reservation_id, item_id, quantity, envelope.operation_id),
        )
        return {"status": "reserved", "reservation_id": reservation_id}

    @staticmethod
    def _book(
        connection: psycopg.Connection, envelope: Envelope, payload: Mapping[str, JSONValue]
    ) -> dict[str, str]:
        appointment_id = uuid4().hex
        slot = payload["slot_start_utc"]
        try:
            # This savepoint clears a losing attempt without discarding its protected receipt.
            with connection.transaction():
                connection.execute(
                    """INSERT INTO retry_lab.appointments
                        (run_id, appointment_id, patient_id, location_id, slot_start_utc, operation_id)
                        VALUES (%s, %s, %s, %s, %s::timestamptz, %s)""",
                    (envelope.run_id, appointment_id, payload["patient_id"], payload["location_id"],
                     slot, envelope.operation_id),
                )
                # All bookings acquire their resource keys in the same order.
                for kind in _BOOKING_RESOURCES:
                    connection.execute(
                        """INSERT INTO retry_lab.allocations
                            (run_id, resource_kind, resource_id, slot_start_utc, appointment_id)
                            VALUES (%s, %s, %s, %s::timestamptz, %s)""",
                        (envelope.run_id, kind, payload[f"{kind}_id"], slot, appointment_id),
                    )
        except UniqueViolation as error:
            if (error.diag.schema_name, error.diag.table_name, error.diag.constraint_name) != (
                "retry_lab", "allocations", "allocation_capacity",
            ):
                raise
            return {"status": "resource_conflict"}
        return {"status": "booked", "appointment_id": appointment_id}

    def _apply_protected(
        self, connection: psycopg.Connection, envelope: Envelope, semantics: dict[str, JSONValue]
    ) -> Outcome:
        receipt_key = (envelope.run_id, _CONSUMER_ID, envelope.event_id)
        operation_key = (envelope.run_id, envelope.operation_type, envelope.operation_id)
        payload = Jsonb(semantics["payload"])
        claimed = connection.execute(
            """INSERT INTO retry_lab.event_receipts
                (run_id, logical_consumer_id, event_id, operation_type, operation_id, payload)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (run_id, logical_consumer_id, event_id) DO NOTHING
                RETURNING event_id""",
            (*receipt_key, envelope.operation_type, envelope.operation_id, payload),
        ).fetchone()
        if claimed is None:
            # Read Committed exposes the winning receipt in this new statement.
            prior = connection.execute(
                """SELECT receipt.operation_type, receipt.operation_id, receipt.payload, results.result
                    FROM retry_lab.event_receipts AS receipt
                    JOIN retry_lab.operation_results AS results USING (run_id, operation_type, operation_id)
                    WHERE receipt.run_id = %s AND receipt.logical_consumer_id = %s AND receipt.event_id = %s""",
                receipt_key,
            ).fetchone()
            return self._replay(prior, semantics, "event")

        # JSON null marks an unfinished claim inside this transaction only. The public
        # result is written before the precommit hook or the transaction can return.
        claimed = connection.execute(
            """INSERT INTO retry_lab.operation_results (run_id, operation_type, operation_id, payload, result)
                VALUES (%s, %s, %s, %s, 'null'::jsonb)
                ON CONFLICT (run_id, operation_type, operation_id) DO NOTHING
                RETURNING operation_id""",
            (*operation_key, payload),
        ).fetchone()
        if claimed is None:
            prior = connection.execute(
                """SELECT operation_type, operation_id, payload, result FROM retry_lab.operation_results
                    WHERE run_id = %s AND operation_type = %s AND operation_id = %s""",
                operation_key,
            ).fetchone()
            return self._replay(prior, semantics, "operation")

        result = self._apply_business(connection, envelope, semantics)
        finalized = connection.execute(
            """UPDATE retry_lab.operation_results SET result = %s
                WHERE run_id = %s AND operation_type = %s AND operation_id = %s AND result = 'null'::jsonb
                RETURNING operation_id""",
            (Jsonb(result), *operation_key),
        ).fetchone()
        if finalized is None:
            raise RuntimeError("operation result could not be finalized")
        return Outcome(result, Disposition.APPLIED)

    @staticmethod
    def _replay(prior: dict | None, semantics: dict[str, JSONValue], kind: str) -> Outcome:
        if prior is None or prior["result"] is None:
            raise RuntimeError("committed binding is missing its final operation result")
        if any(prior[field] != expected for field, expected in semantics.items()):
            raise _IdentityConflict(kind, (prior["operation_type"], prior["operation_id"]))
        return Outcome(prior["result"], Disposition.REPLAYED)

    @staticmethod
    def _has_conflict_table(connection: psycopg.Connection) -> bool:
        row = connection.execute(
            "SELECT to_regclass('retry_lab.delivery_conflicts') IS NOT NULL AS exists"
        ).fetchone()
        return row["exists"]

    def _record_conflict(
        self, connection: psycopg.Connection, envelope: Envelope, conflict: _IdentityConflict
    ) -> Outcome:
        diagnostic_id = uuid4().hex
        presented = (
            envelope.run_id, _CONSUMER_ID, envelope.event_id, envelope.operation_type, envelope.operation_id,
        )
        reference = json.dumps((conflict.kind, presented, conflict.accepted_operation), separators=(",", ":"))
        comparison_sha256 = sha256(reference.encode()).hexdigest()
        with connection.transaction():
            # Existing lab projects can contain runs initialized before diagnostics were added.
            if not self._has_conflict_table(connection):
                connection.execute("SELECT pg_advisory_xact_lock(hashtext('retry_lab.schema'))")
                connection.execute(_CONFLICT_SCHEMA)
            connection.execute(
                """INSERT INTO retry_lab.delivery_conflicts
                    (diagnostic_id, run_id, logical_consumer_id, event_id, operation_type, operation_id,
                     kind, comparison_sha256)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (diagnostic_id, *presented, conflict.kind, comparison_sha256),
            )
        return Outcome(
            {"status": "identity_conflict", "kind": conflict.kind, "diagnostic_id": diagnostic_id},
            Disposition.TERMINAL_REJECT,
        )

    def readback(
        self, run_id: str, scenario: str, *, deadline: float | None = None,
        include_inventory_item: bool = False,
    ) -> dict[str, JSONValue]:
        if scenario not in {"inventory", "scheduling"}:
            raise ContractError("unsupported store scenario")
        # One independent, read-only snapshot keeps counts and records in the same committed view.
        with self._connect_with_deadline(deadline) as connection, connection.transaction():
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            self._require_run(connection, run_id, scenario)
            if scenario == "inventory":
                state = self._read_inventory(connection, run_id)
                if not include_inventory_item:
                    state.pop("item_id")
            else:
                state = self._read_scheduling(connection, run_id)
            receipts = connection.execute(
                """SELECT logical_consumer_id, event_id, operation_type, operation_id FROM retry_lab.event_receipts
                    WHERE run_id = %s ORDER BY logical_consumer_id, event_id""",
                (run_id,),
            ).fetchall()
            results = connection.execute(
                """SELECT operation_type, operation_id, result FROM retry_lab.operation_results
                    WHERE run_id = %s ORDER BY operation_type, operation_id""",
                (run_id,),
            ).fetchall()
            conflicts = []
            if self._has_conflict_table(connection):
                conflicts = connection.execute(
                    """SELECT diagnostic_id, run_id, logical_consumer_id, event_id, operation_type, operation_id,
                              kind, comparison_sha256 FROM retry_lab.delivery_conflicts
                        WHERE run_id = %s ORDER BY diagnostic_id""",
                    (run_id,),
                ).fetchall()
            return {**state, "receipts": receipts, "results": results, "conflicts": conflicts}

    @staticmethod
    def _read_inventory(connection: psycopg.Connection, run_id: str) -> dict[str, JSONValue]:
        [item] = connection.execute(
            "SELECT item_id, stock FROM retry_lab.stock WHERE run_id = %s", (run_id,)
        ).fetchall()
        reservations = connection.execute(
            """SELECT reservation_id, item_id, quantity, operation_id FROM retry_lab.reservations
                WHERE run_id = %s ORDER BY reservation_id""",
            (run_id,),
        ).fetchall()
        return {**item, "reservations": reservations}

    @staticmethod
    def _read_scheduling(connection: psycopg.Connection, run_id: str) -> dict[str, JSONValue]:
        appointments = connection.execute(
            '''SELECT appointment_id, patient_id, location_id, operation_id,
                      to_char(slot_start_utc AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS slot_start_utc
                 FROM retry_lab.appointments WHERE run_id = %s ORDER BY appointment_id''',
            (run_id,),
        ).fetchall()
        allocations = connection.execute(
            '''SELECT appointment_id, resource_kind, resource_id,
                      to_char(slot_start_utc AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS slot_start_utc
                 FROM retry_lab.allocations WHERE run_id = %s
                 ORDER BY resource_kind, resource_id, slot_start_utc''',
            (run_id,),
        ).fetchall()
        return {"appointments": appointments, "allocations": allocations}

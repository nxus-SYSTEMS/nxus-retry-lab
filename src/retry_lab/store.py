"""PostgreSQL delivery transactions and independent committed readbacks."""

from collections.abc import Callable, Mapping
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .contracts import ContractError, Disposition, Envelope, JSONValue, Outcome, ProtectionMode
from .scenarios import inventory


_CONSUMER_ID = "retry-lab"
_SCHEMA = """
CREATE SCHEMA IF NOT EXISTS retry_lab;
CREATE TABLE IF NOT EXISTS retry_lab.runs (
    run_id text PRIMARY KEY,
    scenario text NOT NULL
);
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
"""


class Store:
    """Scope each run to its own rows in the owned database."""

    def __init__(self, dsn: str):
        self._dsn = dsn

    def _connect(self) -> psycopg.Connection:
        # An implicit transaction would turn an explicit transaction block into a savepoint.
        return psycopg.connect(self._dsn, autocommit=True, row_factory=dict_row, connect_timeout=5)

    def initialize(self, run_id: str, scenario: str, seed: Mapping[str, JSONValue]) -> None:
        if scenario != "inventory":
            raise ContractError("unsupported store scenario")
        item_id = seed.get("item_id")
        stock = seed.get("stock")
        if seed.keys() != {"item_id", "stock"} or not isinstance(item_id, str) or not item_id:
            raise ContractError("inventory seed requires an item_id and stock")
        if type(stock) is not int or not 0 <= stock < 2**63:
            raise ContractError("seed stock must be a nonnegative bigint")
        with self._connect() as connection, connection.transaction():
            # IF NOT EXISTS alone does not arbitrate concurrent first-time schema creation.
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('retry_lab.schema'))")
            connection.execute(_SCHEMA)
            connection.execute("INSERT INTO retry_lab.runs VALUES (%s, %s)", (run_id, scenario))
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
        inventory.validate(envelope)
        mode = ProtectionMode(mode)
        with self._connect() as connection, connection.transaction():
            connection.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            self._require_run(connection, envelope.run_id, envelope.scenario)
            if mode == ProtectionMode.PROTECTED:
                outcome = self._apply_protected(connection, envelope)
            else:
                outcome = Outcome(self._reserve(connection, envelope), Disposition.APPLIED)
            if before_commit is not None:
                before_commit()
        return outcome

    @staticmethod
    def _require_run(connection: psycopg.Connection, run_id: str, scenario: str) -> None:
        if connection.execute(
            "SELECT 1 FROM retry_lab.runs WHERE run_id = %s AND scenario = %s", (run_id, scenario)
        ).fetchone() is None:
            raise ContractError("store run does not belong to the scenario")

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

    def _apply_protected(self, connection: psycopg.Connection, envelope: Envelope) -> Outcome:
        receipt_key = (envelope.run_id, _CONSUMER_ID, envelope.event_id)
        operation_key = (envelope.run_id, envelope.operation_type, envelope.operation_id)
        payload = dict(envelope.payload)
        claimed = connection.execute(
            """INSERT INTO retry_lab.event_receipts
                (run_id, logical_consumer_id, event_id, operation_type, operation_id, payload)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (run_id, logical_consumer_id, event_id) DO NOTHING
                RETURNING event_id""",
            (*receipt_key, envelope.operation_type, envelope.operation_id, Jsonb(payload)),
        ).fetchone()
        if claimed is None:
            # A competing receipt becomes visible to this new Read Committed statement.
            prior = connection.execute(
                """SELECT receipt.operation_type, receipt.operation_id, receipt.payload, results.result
                    FROM retry_lab.event_receipts AS receipt
                    JOIN retry_lab.operation_results AS results USING (run_id, operation_type, operation_id)
                    WHERE receipt.run_id = %s AND receipt.logical_consumer_id = %s AND receipt.event_id = %s""",
                receipt_key,
            ).fetchone()
            if prior is None:
                raise RuntimeError("committed receipt is missing its operation result")
            if (prior["operation_type"], prior["operation_id"], prior["payload"]) != (*operation_key[1:], payload):
                raise ContractError("event identity differs from its accepted receipt")
            return Outcome(prior["result"], Disposition.REPLAYED)

        result = self._reserve(connection, envelope)
        connection.execute(
            """INSERT INTO retry_lab.operation_results (run_id, operation_type, operation_id, payload, result)
                VALUES (%s, %s, %s, %s, %s)""",
            (*operation_key, Jsonb(payload), Jsonb(result)),
        )
        return Outcome(result, Disposition.APPLIED)

    def readback(self, run_id: str, scenario: str) -> dict[str, JSONValue]:
        if scenario != "inventory":
            raise ContractError("unsupported store scenario")
        # One independent, read-only snapshot keeps counts and records in the same committed view.
        with self._connect() as connection, connection.transaction():
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            self._require_run(connection, run_id, scenario)
            [item] = connection.execute(
                "SELECT stock FROM retry_lab.stock WHERE run_id = %s", (run_id,)
            ).fetchall()
            reservations = connection.execute(
                """SELECT reservation_id, item_id, quantity, operation_id FROM retry_lab.reservations
                    WHERE run_id = %s ORDER BY reservation_id""",
                (run_id,),
            ).fetchall()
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
            return {"stock": item["stock"], "reservations": reservations, "receipts": receipts, "results": results}

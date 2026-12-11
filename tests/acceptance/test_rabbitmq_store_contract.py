"""Exercise the Store's transaction boundaries against the owned local database."""

from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
import pytest

from retry_lab.contracts import ContractError, Envelope, ProtectionMode
from retry_lab.store import Store


_SEED = {"item_id": "stock", "stock": 10}


def _delivery(run_id):
    return Envelope(run_id, "inventory", "event", "intent", "reserve_inventory",
                    {"item_id": "stock", "quantity": 1})


@pytest.fixture
def isolated_dsn(lab):
    # Schema changes for legacy and deferred-commit cases stay inside their own database.
    name = f"case_{uuid4().hex}"
    with psycopg.connect(lab.db_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield make_conninfo(lab.db_dsn, dbname=name)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.mark.parametrize("mode", tuple(ProtectionMode))
def test_wrong_mode_keeps_the_namespace_untouched(lab, mode):
    store = Store(lab.db_dsn)
    run_id = uuid4().hex
    store.initialize(run_id, "inventory", _SEED, mode=mode)
    before = store.readback(run_id, "inventory")
    wrong_mode = ProtectionMode.NAIVE if mode == ProtectionMode.PROTECTED else ProtectionMode.PROTECTED

    with pytest.raises(ContractError, match="protection mode"):
        store.apply_delivery(
            _delivery(run_id), wrong_mode,
            before_commit=lambda: pytest.fail("wrong mode reached the commit boundary"),
        )
    assert store.readback(run_id, "inventory") == before
    assert store.apply_delivery(_delivery(run_id), mode).result["status"] == "reserved"


def test_legacy_run_remains_inspectable_but_cannot_acquire_a_mode(isolated_dsn):
    with psycopg.connect(isolated_dsn) as session:
        session.execute("CREATE SCHEMA retry_lab")
        session.execute("CREATE TABLE retry_lab.runs (run_id text PRIMARY KEY, scenario text NOT NULL)")
        session.execute(
            """CREATE TABLE retry_lab.stock (
                run_id text REFERENCES retry_lab.runs, item_id text,
                stock bigint NOT NULL CHECK (stock >= 0), PRIMARY KEY (run_id, item_id)
            )"""
        )
        session.execute("INSERT INTO retry_lab.runs VALUES ('old-run', 'inventory')")
        session.execute("INSERT INTO retry_lab.stock VALUES ('old-run', 'stock', 10)")

    store = Store(isolated_dsn)
    for mode in ProtectionMode:
        with pytest.raises(ContractError, match="protection mode"):
            store.apply_delivery(_delivery("old-run"), mode)

    store.initialize("fresh-run", "inventory", _SEED, mode=ProtectionMode.PROTECTED)
    for mode in ProtectionMode:
        with pytest.raises(ContractError, match="protection mode"):
            store.apply_delivery(_delivery("old-run"), mode)
    assert store.readback("old-run", "inventory") == {
        "stock": 10, "reservations": [], "receipts": [], "results": [], "conflicts": [],
    }
    assert store.apply_delivery(_delivery("fresh-run"), ProtectionMode.PROTECTED).result["status"] == "reserved"


def _assert_query_times_out_while_waiting(blocker, wait_query, operation):
    # Observe a server-side lock wait so connection/setup delays cannot satisfy this test.
    deadline = monotonic() + 1.0
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(operation, deadline)
        while monotonic() < deadline and not pending.done():
            if blocker.execute(wait_query).fetchone() == (True,):
                break
            sleep(0.01)
        else:
            pytest.fail("Did not observe the expected PostgreSQL lock wait")
        with pytest.raises(TimeoutError, match="PostgreSQL query"):
            pending.result(timeout=max(0.0, deadline - monotonic()) + 1.0)


def test_independent_readback_has_one_deadline_across_its_queries(lab):
    store = Store(lab.db_dsn)
    run_id = uuid4().hex
    store.initialize(run_id, "inventory", _SEED, mode=ProtectionMode.PROTECTED)
    with psycopg.connect(lab.db_dsn) as held:
        held.execute("LOCK TABLE retry_lab.stock IN ACCESS EXCLUSIVE MODE")
        _assert_query_times_out_while_waiting(
            held,
            """SELECT EXISTS (SELECT FROM pg_locks
                WHERE relation = 'retry_lab.stock'::regclass AND NOT granted)""",
            lambda deadline: store.readback(run_id, "inventory", deadline=deadline),
        )
    assert store.readback(run_id, "inventory", deadline=monotonic() + 3)["stock"] == 10


def test_initialization_deadline_includes_the_outer_commit(isolated_dsn):
    store = Store(isolated_dsn)
    store.initialize("setup-run", "inventory", _SEED, mode=ProtectionMode.NAIVE)
    with psycopg.connect(isolated_dsn) as session:
        session.execute(
            """CREATE FUNCTION retry_lab.wait_at_commit() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                PERFORM pg_advisory_xact_lock(1234, 5678);
                RETURN NULL;
            END;
            $$"""
        )
        session.execute(
            """CREATE CONSTRAINT TRIGGER wait_at_commit AFTER INSERT ON retry_lab.runs
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION retry_lab.wait_at_commit()"""
        )

    with psycopg.connect(isolated_dsn) as held:
        held.execute("SELECT pg_advisory_xact_lock(1234, 5678)")
        _assert_query_times_out_while_waiting(
            held,
            """SELECT EXISTS (SELECT FROM pg_locks
                WHERE locktype = 'advisory' AND classid = 1234 AND objid = 5678
                AND objsubid = 2 AND NOT granted)""",
            lambda deadline: store.initialize(
                "commit-held", "inventory", _SEED, mode=ProtectionMode.PROTECTED, deadline=deadline,
            ),
        )
        assert held.execute(
            "SELECT count(*) FROM retry_lab.runs WHERE run_id = 'commit-held'"
        ).fetchone() == (0,)

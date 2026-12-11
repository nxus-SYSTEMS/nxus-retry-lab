"""Verify that Store observes a run deadline at the libpq boundary."""

import socket
from time import monotonic

import pytest

from retry_lab.contracts import ProtectionMode
from retry_lab.store import Store


def test_expired_store_deadline_stops_before_connection_setup():
    store = Store("this is deliberately not a DSN")
    with pytest.raises(TimeoutError, match="PostgreSQL"):
        store.initialize(
            "run", "inventory", {"item_id": "stock", "stock": 10},
            mode=ProtectionMode.PROTECTED, deadline=monotonic() - 1,
        )


def test_stalled_postgres_handshake_obeys_fractional_deadline():
    # TCP accepts in the kernel, but this local stand-in never answers libpq's startup.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        store = Store(f"hostaddr=127.0.0.1 port={port} sslmode=disable gssencmode=disable")
        started = monotonic()
        with pytest.raises(TimeoutError, match="connection"):
            store.readback("run", "inventory", deadline=started + 0.1)
        elapsed = monotonic() - started
        assert 0.075 <= elapsed < 1.5

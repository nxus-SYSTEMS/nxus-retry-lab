"""Fixtures for acceptance tests against actual, isolated lab services."""
from pathlib import Path
import uuid

import pytest

from retry_lab.environment import LabEnvironment

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def lab():
    environment = LabEnvironment(ROOT)
    name = f"retry-test-{uuid.uuid4().hex[:12]}"
    endpoints = environment.start(name)
    try:
        yield endpoints
    finally:
        environment.reset(name, name)

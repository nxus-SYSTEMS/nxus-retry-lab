"""Fixtures for acceptance tests against actual, isolated lab services."""
from contextlib import contextmanager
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


@contextmanager
def _owned_comparison_project():
    environment = LabEnvironment(ROOT)
    name = f"retry-brokers-{uuid.uuid4().hex[:12]}"
    try:
        yield environment, environment.start(name, profile="broker-comparison")
    finally:
        if (environment.state / f"{name}.env").is_file():
            environment.reset(name, name)


@pytest.fixture(scope="session")
def comparison_lab():
    with _owned_comparison_project() as (environment, endpoints):
        with environment.comparison(endpoints.project) as session:
            yield session.ready()


@pytest.fixture
def cli_comparison_project():
    with _owned_comparison_project() as (_, endpoints):
        # The CLI child acquires this project's operation lock itself.
        yield endpoints.project

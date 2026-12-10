"""Test the command's public error and progress contract."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def invoke(*arguments):
    return subprocess.run(
        [sys.executable, "-B", "-m", "retry_lab", *arguments],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True, text=True, timeout=20,
    )


@pytest.mark.parametrize("command", ("start", "run", "compare", "reset"))
def test_supported_commands_offer_specific_help(command):
    response = invoke(command, "--help")
    assert response.returncode == 0
    assert "--project" in response.stdout


def test_invalid_scenario_uses_validation_exit_status(tmp_path):
    destination = tmp_path / "proof"
    response = invoke("compare", "--project", "fake", "--scenario", "unavailable",
                      "--output", str(destination))
    assert response.returncode == 1
    assert "scenario" in response.stderr.lower()
    assert not destination.exists()


def test_reset_requires_matching_confirmation_before_service_access():
    response = invoke("reset", "--project", "owned-lab", "--confirm", "another-lab")
    assert response.returncode == 1
    assert "confirm" in response.stderr.lower()


def test_compare_refuses_existing_output_before_service_access(tmp_path):
    destination = tmp_path / "proof"
    destination.mkdir()
    marker = destination / "trace.txt"
    marker.write_text("existing")
    response = invoke("compare", "--project", "not-started", "--scenario", "inventory",
                      "--output", str(destination))
    assert response.returncode == 1
    assert "output" in response.stderr.lower()
    assert marker.read_text() == "existing"

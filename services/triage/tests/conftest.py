"""Shared fixtures for the triage test suite (no network, no services)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from triage.config import load_config
from triage.models import load_candidate, load_crossmatch

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = PACKAGE_ROOT / "tests" / "fixtures"
CANDIDATE_DIR = FIXTURE_DIR / "candidates"
CROSSMATCH_DIR = FIXTURE_DIR / "crossmatch"
POLICY_DIR = FIXTURE_DIR / "policies"
CONFIG_PATH = POLICY_DIR / "policy_default.yaml"
GATE_OFF_CONFIG_PATH = POLICY_DIR / "policy_gate_off.yaml"

# Fixed evaluation clock: every decision in the suite runs at this instant.
NOW = datetime(2026, 12, 15, 0, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="session")
def config():
    """Gate-ON policy (tests/fixtures/policies/policy_default.yaml)."""
    return load_config(str(CONFIG_PATH))


@pytest.fixture(scope="session")
def gate_off_config():
    """Gate-OFF policy with two pi_admin approvals + reason (policy_gate_off.yaml)."""
    return load_config(str(GATE_OFF_CONFIG_PATH))


def load_candidate_fixture(name: str):
    """Load a candidate fixture by stem (e.g. "candidate_known_match")."""
    return load_candidate(str(CANDIDATE_DIR / f"{name}.json"))


def load_crossmatch_fixture(name: str):
    """Load a cross-match fixture by stem (mirrors the candidate name)."""
    return load_crossmatch(str(CROSSMATCH_DIR / f"{name}.json"))
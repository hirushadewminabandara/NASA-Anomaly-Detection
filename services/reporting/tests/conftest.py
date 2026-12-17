"""Shared fixtures for the reporting test suite (offline; no network - R11)."""

from __future__ import annotations

from pathlib import Path

import pytest

from reporting.adapters.fixture_candidates import load_candidate, load_registry_stub
from reporting.config import ReportingConfig

SERVICE_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = SERVICE_ROOT / "tests" / "fixtures"


@pytest.fixture(scope="session")
def config() -> ReportingConfig:
    return ReportingConfig.load(SERVICE_ROOT / "config.example.yaml")


@pytest.fixture
def transient_candidate() -> dict:
    return load_candidate(FIXTURES / "candidates" / "candidate_transient.json")


@pytest.fixture
def transit_candidate() -> dict:
    return load_candidate(FIXTURES / "candidates" / "candidate_transit.json")


@pytest.fixture
def registry_stub():
    return load_registry_stub(FIXTURES / "registry_stub" / "existing_designations.json")


@pytest.fixture
def report_anchor() -> dict:
    import yaml

    anchor_path = FIXTURES / "reports" / "sample_report_draft.yaml"
    return yaml.safe_load(anchor_path.read_text(encoding="utf-8"))


@pytest.fixture
def report(config, transient_candidate):
    """A fresh DRAFT report built from the §4.5 transient fixture."""
    from reporting.build_report import build_report

    return build_report(transient_candidate, config)


@pytest.fixture
def finalized_report(report, config):
    """DRAFT report with exports URIs set (tmp) and the package finalized."""
    from reporting.build_report import finalize_package

    report.exports.json_uri = "file:///tmp/report.json"
    report.exports.voevent_uri = "file:///tmp/voevent.xml"
    report.exports.pdf_uri = "file:///tmp/report.pdf"
    finalize_package(report)
    return report
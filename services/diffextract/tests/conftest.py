"""Shared fixtures for the diffextract test suite.

Session-scoped loads keep the suite fast (the engine runs take ~2-4 s
each; exposures are loaded once and reused). Exposure fixtures are
treated as READ-ONLY: tests that need modified pixels build a new
ExposureInput from ``.data.copy()`` (the ``synthetic_from`` factory
does this for you).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = SERVICE_ROOT / "tests" / "fixtures"
CONFIG_PATH = SERVICE_ROOT / "config.example.yaml"
AVSC_PATH = FIXTURES_DIR / "schemas" / "astra.detection.v1.avsc"
STACK_DIR = FIXTURES_DIR / "exposures" / "stack_5"
CASES_DIR = FIXTURES_DIR / "exposures" / "cases"
GROUND_TRUTH_PATH = FIXTURES_DIR / "ground_truth" / "injected_sources.json"


@pytest.fixture(scope="session")
def config():
    from diffextract.config import DiffExtractConfig

    return DiffExtractConfig.from_yaml(CONFIG_PATH)


@pytest.fixture(scope="session")
def ground_truth() -> dict:
    return json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def avsc_schema() -> dict:
    return json.loads(AVSC_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def stack() -> list:
    from diffextract.adapters import load_reference_stack

    return load_reference_stack(STACK_DIR)


def _case(name: str):
    from diffextract.adapters import load_exposure

    return load_exposure(CASES_DIR / name)


@pytest.fixture(scope="session")
def clean_exposure():
    return _case("clean.fits")


@pytest.fixture(scope="session")
def injected_exposure():
    return _case("injected.fits")


@pytest.fixture(scope="session")
def extended_exposure():
    return _case("extended.fits")


@pytest.fixture(scope="session")
def saturated_exposure():
    return _case("saturated.fits")


@pytest.fixture(scope="session")
def bad_wcs_exposure():
    return _case("bad_wcs.fits")


@pytest.fixture
def synthetic_from(injected_exposure):
    """Factory: new ExposureInput reusing the injected fixture's WCS,
    variance plane and metadata (pixels supplied by the test)."""
    from diffextract.models import ExposureInput

    def _make(data, *, exposure_id: str = "synthetic"):
        base = injected_exposure
        return ExposureInput(
            exposure_id=exposure_id,
            data=np.asarray(data, dtype=float).copy(),
            variance=base.variance.copy(),
            wcs=base.wcs,
            wcs_error=None,
            mjd_tdb=base.mjd_tdb,
            exptime=base.exptime,
            filter_id=base.filter_id,
            bandpass_version=base.bandpass_version,
            survey=base.survey,
            saturation_level_adu=base.saturation_level_adu,
            psf_sigma_pix=base.psf_sigma_pix,
        )

    return _make

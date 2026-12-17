"""Shared test fixtures - offline, synthetic only (D10/D11, R10).

No network at test time: the light curves, registry stubs and the candidate
schema anchor are the committed fixtures under ``tests/fixtures/``. The
production MAST path is documented in the package but never executed here.

The canonical target position and centroid seed below are used by the e2e
tests AND by the committed candidate schema anchor
(``tests/fixtures/candidates/transit_candidate.json``). Changing them changes
the anchor - regenerate it with the same code path.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from exoplanet.adapters.fixture_lightcurves import (
    load_ground_truth,
    load_lightcurve,
    load_registry_fixtures,
)
from exoplanet.config import ExoplanetConfig

TESTS_DIR = Path(__file__).resolve().parent
PKG_DIR = TESTS_DIR.parent
FIXTURES_DIR = TESTS_DIR / "fixtures"
CONFIG_PATH = PKG_DIR / "config.example.yaml"

TARGET_POSITION = {
    "ra_icrs_deg": 84.29121,
    "dec_icrs_deg": -71.3132,
    "position_uncertainty_arcsec": 0.04,
    "tic_id": "000000001",
}
CENTROID_SEED = 42
CENTROID_BASELINE_PIX = 500.0
CENTROID_NOISE_PIX = 0.01


@pytest.fixture(scope="session")
def config() -> ExoplanetConfig:
    return ExoplanetConfig.load(CONFIG_PATH)


@pytest.fixture(scope="session")
def registry_fixtures() -> dict:
    return load_registry_fixtures(FIXTURES_DIR / "registry")


@pytest.fixture(scope="session")
def transit_ground_truth() -> dict:
    return load_ground_truth(FIXTURES_DIR / "lightcurves" / "transit_injected.json")


@pytest.fixture(scope="session")
def transit_lc(transit_ground_truth):
    return load_lightcurve(
        FIXTURES_DIR / "lightcurves" / "transit_injected.csv",
        target_id=transit_ground_truth["target_id"],
        mission=transit_ground_truth["mission"],
        sector=transit_ground_truth["sector"],
    )


@pytest.fixture(scope="session")
def transit_centroid(transit_lc):
    """On-target synthetic centroid series (seed 42): in/out shift ~ 0."""
    rng = np.random.default_rng(CENTROID_SEED)
    n = int(transit_lc.time.size)
    return (
        CENTROID_BASELINE_PIX + rng.normal(0.0, CENTROID_NOISE_PIX, n),
        CENTROID_BASELINE_PIX + rng.normal(0.0, CENTROID_NOISE_PIX, n),
    )


@pytest.fixture
def load_fixture_lc():
    """Loader for the committed fixture light curves by name."""

    def _load(name: str, target_id: str | None = None):
        return load_lightcurve(
            FIXTURES_DIR / "lightcurves" / f"{name}.csv",
            target_id=target_id or f"TIC-{name}",
            mission="TESS",
            sector=1,
        )

    return _load


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES_DIR
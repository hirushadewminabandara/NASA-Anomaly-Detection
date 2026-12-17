"""Fixture-backed light-curve / registry / candidate loaders (scope D1, D11).

Loads the committed synthetic fixtures (CSV light curves, JSON registry stubs,
JSON candidate schema anchor). Handles TESS/Kepler/K2 cadence conventions by
inferring the cadence from the time array when not supplied. No network.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np

from ..models import LightCurve

REQUIRED_COLUMNS = ("time", "flux", "flux_err")
OPTIONAL_COLUMNS = ("timecorr", "quality", "sap_flux", "pdcsap_flux")

# Mission cadence conventions (§3.8): TESS short=120s/200s, Kepler/K2 long~30m.
MISSION_CADENCE_DEFAULTS = {"TESS": 120.0, "KEPLER": 1800.0, "K2": 1800.0}


def _to_float_array(rows: list[dict], col: str) -> np.ndarray | None:
    if col not in (rows[0].keys() if rows else []):
        return None
    vals = rows[0].get(col)
    if vals in (None, ""):
        # column present but empty for the first row; check all
        if all((r.get(col) in (None, "")) for r in rows):
            return None
    out = []
    for r in rows:
        v = r.get(col)
        out.append(float(v) if v not in (None, "") else np.nan)
    return np.array(out, dtype=float)


def load_lightcurve(
    path: str | Path,
    target_id: str = "",
    mission: str = "TESS",
    author: str = "SPOC",
    sector: int | None = None,
    cadence_seconds: float | None = None,
) -> LightCurve:
    """Load a CSV light curve (columns: time, flux, flux_err[, timecorr,
    quality, sap_flux, pdcsap_flux])."""
    path = Path(path)
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fieldnames = tuple(reader.fieldnames or ())
        rows = list(reader)
    missing = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
    if missing:
        raise ValueError(f"light curve {path.name}: missing required columns {missing}")
    if not rows:
        raise ValueError(f"light curve {path.name}: no rows")

    time = np.array([float(r["time"]) for r in rows], dtype=float)
    flux = np.array([float(r["flux"]) for r in rows], dtype=float)
    flux_err_arr = _to_float_array(rows, "flux_err")
    if flux_err_arr is None:
        flux_err_arr = np.full_like(flux, 1e-6)
    timecorr = _to_float_array(rows, "timecorr")
    quality_arr = _to_float_array(rows, "quality")
    quality = None if quality_arr is None else quality_arr.astype(np.int64)
    sap = _to_float_array(rows, "sap_flux")
    pdcsap = _to_float_array(rows, "pdcsap_flux")

    if cadence_seconds is None:
        if time.size > 1:
            cadence_seconds = float(np.median(np.diff(time))) * 86400.0
        else:
            cadence_seconds = MISSION_CADENCE_DEFAULTS.get(mission, 120.0)

    return LightCurve(
        time=time,
        flux=flux,
        flux_err=flux_err_arr,
        timecorr=timecorr,
        quality=quality,
        sap_flux=sap,
        pdcsap_flux=pdcsap,
        photometry_source="PDCSAP" if pdcsap is not None else "SAP",
        target_id=target_id,
        mission=mission,
        author=author,
        sector=sector,
        cadence_seconds=cadence_seconds,
    )


def load_ground_truth(path: str | Path) -> dict[str, Any]:
    """Load the injected-transit ground truth JSON (period/epoch/depth/...)."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_registry_fixtures(directory: str | Path) -> dict[str, list[dict]]:
    """Load the registry stub fixtures into the crossmatch input shape."""
    directory = Path(directory)
    out: dict[str, list[dict]] = {
        "nasa_exoplanet_archive": [],
        "tess_eb": [],
        "toi_koi": [],
    }
    mapping = {
        "nasa_exoplanet_archive": "nexsci_fixture.json",
        "tess_eb": "tess_eb_fixture.json",
        "toi_koi": "toi_koi_fixture.json",
    }
    for key, fname in mapping.items():
        p = directory / fname
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            out[key] = data if isinstance(data, list) else data.get("entries", [])
    return out


def load_candidate_schema(path: str | Path) -> dict[str, Any]:
    """Load the expected TransitCandidate shape anchor (schema test)."""
    return json.loads(Path(path).read_text(encoding="utf-8"))
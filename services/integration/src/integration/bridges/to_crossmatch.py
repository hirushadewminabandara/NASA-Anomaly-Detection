"""DetectionRecord -> crossmatch candidate input bridge (task R2 step 5).

crossmatch consumes a parent section 4.5 ``astra.candidate.v1`` record
JSON through its OWN loader (``crossmatch.engine.load_candidate`` -
called, never re-implemented). This bridge writes that record subset
from the DetectionRecord (+ the anomaly ScoreResult's real_probability),
materializes the integration-owned catalog fixtures for the candidate
id, and validates fixture presence before the engine runs.

Scenario (documented, asserted by tests/test_pipeline_e2e.py):
``no_match_everywhere`` - every required catalog answers
NO_MATCH_WITHIN_COVERAGE, so the global known posterior stays at the
NO_COUNTERPART prior, the maximum identity tier is NO_MATCH, coverage
utility is 1.0, every query is terminal, the MPC screen is
SCREENED_CLEAR, and triage routes the candidate to PENDING_REVIEW with
the gate ON.

candidate_id is a UUIDv5 derived from the detection_id (deterministic
across runs): parent 5.3 wants uuid candidate ids, and the deterministic
derivation lets the committed catalog fixtures (keyed
``<catalog>_<candidate_id>.json``) match the runtime id. The namespace
and prefix are pinned here and recorded in TODO.md.

Documented mappings (compatibility report):
- detection_summary.survey <- DetectionRecord.extension["survey"] (the
  real module value, e.g. "ROMAN-SIM"; the web MOCKS used the literal
  "ROMAN_SIMULATED" - value-level divergence recorded in TODO.md).
- independent_exposures / snr_by_exposure / combined_snr: a single
  science exposure per run -> 1 / [snr] / snr (multi-exposure
  aggregation is a TODO.md deferred note).
- position.covariance_arcsec2 <- [cov_alpha_star_arcsec2,
  cov_alpha_delta_arcsec2, cov_delta_arcsec2] in crossmatch's documented
  [var_ra, cov_ra_dec, var_dec] order; treating alpha* variance as ra
  variance is the tangent-plane approximation (cos dec ~ 0.9992 at the
  fixture dec; TODO.md).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from anomaly.models import ScoreResult
from diffextract.models import DetectionRecord

#: Pinned candidate-id derivation (recorded in TODO.md).
CANDIDATE_ID_PREFIX = "astra-integration:candidate:v1:"

#: The six Phase 1 required catalogs (PHASE1_SPECIFICATION section 3)
#: and their fixture release labels.
CATALOG_RELEASES: dict[str, str] = {
    "gaia_dr4": "DR4",
    "twomass": "2023",
    "allwise": "allwise-2026-12-13",
    "ned": "ned-2026-12-13-snapshot",
    "simbad": "simbad-operational",
    "mpc": "mpc-epoch-of-date",
}

#: The scenario's coverage answer for every catalog (informative AND
#: terminal -> coverage_utility 1.0, evidence COMPLETE, SCREENED_CLEAR).
NO_MATCH_STATE = "NO_MATCH_WITHIN_COVERAGE"


class CatalogFixtureError(ValueError):
    """Raised when catalog fixtures cannot be materialized/validated."""


def candidate_id_for(detection_id: str) -> str:
    """Deterministic UUIDv5 candidate id for a detection id."""
    return str(uuid.uuid5(uuid.NAMESPACE_OID, CANDIDATE_ID_PREFIX + detection_id))


def build_crossmatch_candidate_record(
    record: DetectionRecord,
    score_result: ScoreResult | None,
) -> dict[str, Any]:
    """Build the section 4.5 subset crossmatch.engine.load_candidate
    consumes (schema_version, candidate_id, position, detection_summary,
    scores.real_probability, quality_flags)."""
    photo = record.photometry
    survey = str((record.extension or {}).get("survey") or "ROMAN-SIM")
    filters = [photo.filter_id] if photo.filter_id else []
    snr = float(photo.snr) if photo.snr is not None else 0.0
    flux = photo.flux_njy
    real_probability: float | None = None
    if score_result is not None and score_result.real_probability is not None:
        real_probability = float(score_result.real_probability)
    return {
        "schema_version": "astra.candidate.v1",
        "candidate_id": candidate_id_for(record.detection_id),
        "position": {
            "ra_icrs_deg": float(record.ra_icrs_deg),
            "dec_icrs_deg": float(record.dec_icrs_deg),
            "covariance_arcsec2": [
                float(record.position_covariance.cov_alpha_star_arcsec2),
                float(record.position_covariance.cov_alpha_delta_arcsec2),
                float(record.position_covariance.cov_delta_arcsec2),
            ],
            "epoch_mjd_tdb": float(record.epoch_mjd_tdb),
            "healpix_nside64": int(record.healpix_nside64),
        },
        "detection_summary": {
            "survey": survey,
            "filters": filters,
            "independent_exposures": 1,
            "snr_by_exposure": [snr],
            "combined_snr": snr,
            "negative_residual": bool(flux is not None and flux < 0.0),
            "quality_flags": list(record.quality_flags),
        },
        "scores": {"real_probability": real_probability},
    }


def write_candidate_json(path: str | Path, candidate_record: dict[str, Any]) -> Path:
    """Write the crossmatch candidate JSON (the sibling loader consumes
    it from disk - task R1: call their loaders)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(candidate_record, indent=2) + "\n", encoding="utf-8")
    return p


def materialize_catalog_fixtures(
    candidate_id: str,
    target_dir: str | Path,
    *,
    retrieved_at: str,
) -> list[Path]:
    """Write the six no-match catalog fixtures (crossmatch fixture format:
    ``<fixture_dir>/<catalog>_<candidate_id>.json``). Deterministic per
    scenario; returns the written paths."""
    out_dir = Path(target_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for catalog, release in CATALOG_RELEASES.items():
        payload = {
            "catalog": catalog,
            "release": release,
            "retrieved_at": retrieved_at,
            "coverage_state": NO_MATCH_STATE,
            "local_depth_mag": None,
            "footprint": {},
            "error": None,
            "matches": [],
        }
        path = out_dir / f"{catalog}_{candidate_id}.json"
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        written.append(path)
    return written


def ensure_catalog_fixtures(candidate_id: str, fixture_dir: str | Path) -> list[str]:
    """Catalog keys whose fixture file is missing for this candidate id.
    The pipeline turns a non-empty list into an IntegrationError (CLI
    exit 1) - fixtures are authoritative, never silently generated over
    a committed set."""
    return [
        catalog
        for catalog in CATALOG_RELEASES
        if not (Path(fixture_dir) / f"{catalog}_{candidate_id}.json").is_file()
    ]

"""Pipeline orchestrator (parent §3.8 Argo DAG shape, scope D9).

preprocessing -> BLS -> TLS -> vetting -> classifier -> registry -> emit.

Deterministic given the same inputs (R8): the synthetic fixtures are static,
BLS/TLS are deterministic grid searches, and ``candidate_id`` (UUIDv5) +
``evidence_hash`` (SHA-256) are derived from the canonical candidate science
payload (target/search/vetting/registry parameters; storage URIs excluded), so
the same light curve always yields the same identity + evidence hash.

Persistence is NOT imported (D9/D10): the candidate is emitted as a dict/JSON
in the §4.8 schema. Wiring into services/persistence is a future tract.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from . import __version__
from .bls import bls_search
from .classifier import classify
from .config import ExoplanetConfig
from .models import (
    BLSResult,
    LightCurve,
    RegistryInfo,
    RegistryResult,
    SearchInfo,
    TargetInfo,
    TransitCandidate,
    VettingInfo,
    VettingResult,
)
from .preprocessing import preprocess
from .registry import crossmatch_registry
from .tls import tls_search
from .vetting import hard_gates, run_vetting

# §4.1: candidate_id is a UUIDv5 derivation (the integration harness pins a
# UUIDv5 over NAMESPACE_OID; the exoplanet track uses the same namespace).
_CANDIDATE_NAMESPACE = uuid.NAMESPACE_OID
_CANDIDATE_PREFIX = "astra-exoplanet:candidate:v1:"


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _strip_uris(d: dict[str, Any]) -> dict[str, Any]:
    """Deep-copy a block dict, dropping every ``*_uri`` key (storage URIs are
    environment-dependent and excluded from the deterministic evidence hash)."""
    out: dict[str, Any] = {}
    for k, v in d.items():
        if k.endswith("_uri"):
            continue
        out[k] = _strip_uris(v) if isinstance(v, dict) else v
    return out


def science_payload(
    target: dict[str, Any],
    search: dict[str, Any],
    vetting: dict[str, Any],
    registry: dict[str, Any],
) -> dict[str, Any]:
    """The canonical evidence payload: target/search/vetting/registry with all
    URIs stripped. candidate_id and evidence_hash derive from this."""
    return {
        "schema_version": "astra.transit-candidate.v1",
        "target": _strip_uris(target),
        "search": _strip_uris(search),
        "vetting": _strip_uris(vetting),
        "registry": _strip_uris(registry),
    }


def derive_identity(payload: dict[str, Any]) -> tuple[str, str]:
    """(candidate_id UUIDv5, evidence_hash SHA-256) from the canonical payload."""
    canon = _canonical_json(payload)
    candidate_id = str(uuid.uuid5(_CANDIDATE_NAMESPACE, _CANDIDATE_PREFIX + canon))
    evidence_hash = hashlib.sha256(canon.encode("utf-8")).hexdigest()
    return candidate_id, evidence_hash


def _placeholder_uris(candidate_id: str) -> dict[str, str]:
    stem = candidate_id.split("-")[0]
    return {
        "periodogram": f"s3://astra-exoplanet/candidates/{stem}/bls-tls.parquet",
        "folded": f"s3://astra-exoplanet/candidates/{stem}/folded.parquet",
        "replay": f"s3://astra-replay/transits/{stem}/v1.json",
        "centroid": f"s3://astra-exoplanet/candidates/{stem}/centroids.json",
        "nexsci": f"s3://astra-evidence/registries/{stem}/nexsci.json",
        "tess_eb": f"s3://astra-evidence/registries/{stem}/tess-eb.json",
    }


def build_candidate(
    lc: LightCurve,
    bls: BLSResult,
    tls_sde: float | None,
    vetting_result: VettingResult,
    registry_result: RegistryResult,
    target_position: dict[str, Any] | None = None,
    output_dir: str | Path | None = None,
) -> TransitCandidate:
    """Assemble the §4.8 TransitCandidate from the pipeline results."""
    pos = target_position or {}
    sectors = [lc.sector] if lc.sector is not None else list(pos.get("sectors", []))
    target = TargetInfo(
        target_id=lc.target_id or str(pos.get("target_id", "")),
        tic_id=pos.get("tic_id"),
        ra_icrs_deg=pos.get("ra_icrs_deg"),
        dec_icrs_deg=pos.get("dec_icrs_deg"),
        position_uncertainty_arcsec=pos.get("position_uncertainty_arcsec"),
        mission=lc.mission,
        sectors=sectors,
        author=lc.author,
        cadence_seconds=lc.cadence_seconds,
    )
    search = SearchInfo(
        period_days=bls.period_days,
        epoch_bjd_tdb=bls.epoch_bjd_tdb,
        depth_ppm=bls.depth_ppm,
        duration_hours=bls.duration_hours,
        bls_depth_snr=bls.bls_depth_snr,
        bls_sde=bls.bls_sde,
        transit_count=bls.transit_count,
        periodogram_uri="",
        folded_lightcurve_uri="",
        period_error_days=bls.period_error_days,
        epoch_error_days=bls.epoch_error_days,
        depth_error_ppm=bls.depth_error_ppm,
        duration_error_hours=bls.duration_error_hours,
        tls_sde=tls_sde,
    )
    m = vetting_result.metrics
    c = m.centroid
    vetting = VettingInfo(
        disposition=vetting_result.disposition,
        planet_candidate_probability=vetting_result.planet_candidate_probability,
        hard_gates_passed=vetting_result.hard_gates_passed,
        model_version=vetting_result.model_version,
        odd_even_depth_difference_ppm=m.odd_even_depth_difference_ppm,
        odd_even_significance=m.odd_even_significance,
        secondary_eclipse_significance=m.secondary_eclipse_significance,
        centroid_shift_significance=(c.z_centroid if c else None),
        centroid_method=vetting_result.centroid_method,
        contamination_ratio=m.contamination_ratio,
    )
    registry = RegistryInfo(
        confirmed_planet_match_posterior=registry_result.confirmed_planet_match_posterior,
        tess_eb_match_posterior=registry_result.tess_eb_match_posterior,
        toi_koi_match=registry_result.toi_koi_match,
    )

    payload = science_payload(target.to_dict(), search.to_dict(), vetting.to_dict(), registry.to_dict())
    candidate_id, evidence_hash = derive_identity(payload)

    uris = _placeholder_uris(candidate_id)
    search.periodogram_uri = uris["periodogram"]
    search.folded_lightcurve_uri = uris["folded"]
    vetting.centroid_manifest_uri = uris["centroid"]
    registry.exoplanet_archive_query_manifest = uris["nexsci"]
    registry.tess_eb_query_manifest = uris["tess_eb"]
    replay_manifest_uri = uris["replay"]

    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        replay_manifest_uri = str(out / f"{candidate_id}.replay.json")

    return TransitCandidate(
        candidate_id=candidate_id,
        assertion_version=1,
        target=target,
        search=search,
        vetting=vetting,
        registry=registry,
        evidence_hash=evidence_hash,
        replay_manifest_uri=replay_manifest_uri,
    )


def _write_replay_manifest(
    pp: Any, bls: BLSResult, tls_sde: float | None, candidate: TransitCandidate, out_dir: Path
) -> Path:
    """Write a replayable manifest + periodogram CSV when output_dir is set
    (D3: every transformation preserved; the production target is Parquet, the
    offline scaffold writes CSV/JSON - documented choice)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = candidate.candidate_id
    manifest = {
        "candidate_id": candidate.candidate_id,
        "evidence_hash": candidate.evidence_hash,
        "pipeline_version": __version__,
        "preprocessing_replay": pp.replay_record,
        "bls": {
            "period_days": bls.period_days,
            "epoch_bjd_tdb": bls.epoch_bjd_tdb,
            "depth_ppm": bls.depth_ppm,
            "duration_hours": bls.duration_hours,
            "bls_sde": bls.bls_sde,
            "bls_depth_snr": bls.bls_depth_snr,
            "transit_count": bls.transit_count,
            "passed_gates": bls.passed_gates,
        },
        "tls_sde": tls_sde,
    }
    path = out_dir / f"{stem}.replay.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    if bls.period_grid is not None and bls.periodogram is not None:
        np.savetxt(
            out_dir / f"{stem}.periodogram.csv",
            np.column_stack([bls.period_grid, bls.periodogram]),
            delimiter=",",
            header="period_days,power",
            comments="",
        )
    return path


def run_pipeline(
    lc: LightCurve,
    config: ExoplanetConfig,
    registry_fixtures: dict[str, list[dict]] | None = None,
    centroid_series: tuple[Any, Any] | None = None,
    gaia_neighborhood: list[dict] | None = None,
    target_position: dict[str, Any] | None = None,
    output_dir: str | Path | None = None,
) -> TransitCandidate:
    """Full chain: preprocess -> BLS -> TLS -> vetting -> classify -> registry
    -> emit. Deterministic given the same inputs.

    Two-pass preprocessing (§3.8 item 1): outlier removal must not clip a deep
    eclipse before a transit mask exists, so pass 1 normalizes+flattens only
    (``remove_outliers=False``) for detection, the detected mask then protects
    candidate transits, and pass 2 produces the cleaned light curve the final
    search + vetting run on."""
    max_dur = config.bls.duration_max_days
    pp_detect = preprocess(
        lc,
        config.preprocessing,
        max_trial_duration_days=max_dur,
        remove_outliers=False,
    )
    bls_detect = bls_search(pp_detect, config.bls)
    pp = preprocess(
        lc,
        config.preprocessing,
        max_trial_duration_days=max_dur,
        transit_mask=bls_detect.in_transit_mask,
    )
    bls = bls_search(pp, config.bls)
    tls = tls_search(pp, bls, config.tls, config.bls)
    # The centroid series arrives aligned with the RAW light curve; reindex it
    # onto the points that survived outlier removal so it matches the BLS mask.
    if centroid_series is not None:
        col, row = centroid_series
        ki = pp.kept_indices
        n_raw = int(np.asarray(lc.time).size)
        if ki is not None and np.asarray(col).size == n_raw and n_raw != int(pp.time.size):
            centroid_series = (np.asarray(col)[ki], np.asarray(row)[ki])
    metrics = run_vetting(pp, bls, config.vetting, centroid_series, gaia_neighborhood)
    gates_passed, _gate_detail = hard_gates(metrics, bls, config.vetting)
    vetting_result = classify(metrics, bls, config.vetting, config.classifier, gates_passed)
    if registry_fixtures:
        registry_result = crossmatch_registry(bls, registry_fixtures, config.registry)
    else:
        registry_result = RegistryResult()
    candidate = build_candidate(
        lc, bls, tls.tls_sde, vetting_result, registry_result, target_position, output_dir
    )
    if output_dir is not None:
        _write_replay_manifest(pp, bls, tls.tls_sde, candidate, Path(output_dir))
    return candidate
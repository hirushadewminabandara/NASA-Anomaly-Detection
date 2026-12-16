"""Pipeline orchestrator (task R2 steps 1-10).

Runs the full science chain on real fixture data and proves the modules
compose. Every engine is called through its OWN entry point; every
boundary is crossed through a bridge; the assembled record is validated
against the REAL web zod schema; the compatibility report records every
boundary mapping.

Chain (task R2):
  1. diffextract ``engine.run`` on the injected.fits fixture with the
     stack_5 reference -> ExtractionResult with >= 1 DetectionRecord,
     Avro-validated by diffextract's OWN ``validate_detection_record``
     (``engine.run(avsc_path=...)`` round-trips every emitted record
     through fastavro against the vendored avsc).
  2. Bridge to anomaly: deterministic feature vector + seeded synthetic
     light curve keyed by detection_id; feature_hash via anomaly's own
     ``compute_feature_hash`` (called, never re-implemented).
  3. Anomaly model fixtures written for the bridge feature_hash into the
     integration-owned models_dir (anomaly config patched at load time -
     the sibling file is never modified).
  4. ``AnomalyEngine.score`` -> ScoreResult (the scenario asserts a
     scored, non-abstained run).
  5. Bridge to crossmatch: section 4.5 candidate JSON (consumed by
     crossmatch's OWN ``load_candidate``) + integration-owned catalog
     fixtures for the deterministic candidate id (scenario:
     no_match_everywhere).
  6. ``crossmatch_candidate`` -> CrossMatchResult.
  7. Bridge to triage: candidate + CrossMatchResult.to_dict() verbatim
     (consumed by triage's OWN loaders) -> ``decide`` -> TriageDecision.
  8. Assemble the section 4.5 candidate record (all blocks + Phase 1
     section 4.2 evidence fields + extension block + provenance).
  9. Validate the assembled record against the real web zod schema
     (node/tsx; exit 0 required, else ZodValidationFailure -> CLI 3).
 10. Emit the compatibility report (boundary-by-boundary field mapping).

clean.fits path (documented outcome, task R5): zero detections -> the
pipeline completes with an empty candidate list and exit 0; zod
validation is skipped because there is no record to validate. The note
field carries the documented outcome.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from anomaly.config import AnomalyConfig
from anomaly.engine import AnomalyEngine
from anomaly.feature_hash import canonical_sha256
from crossmatch.config import CrossmatchConfig
from crossmatch.engine import crossmatch_candidate
from crossmatch.engine import load_candidate as load_crossmatch_candidate
from diffextract.adapters import fixture_images
from diffextract.config import DiffExtractConfig
from diffextract.engine import run as run_diffextract
from triage.config import TriageConfig, load_config as load_triage_config
from triage.engine import decide as decide_triage
from triage.models import load_candidate as load_triage_candidate
from triage.models import load_crossmatch as load_triage_crossmatch

from integration.bridges import anomaly_models, diff_to_anomaly, to_candidate, to_crossmatch, to_triage
from integration.bridges.adapter_to_diffextract import (
    AdapterStepResult,
    BridgeError as AdapterBridgeError,
    load_alert_exposures,
)
from integration.compatibility import build_report, render_markdown
from integration.config import IntegrationConfig
from integration.validate_zod import NodeToolchainUnavailable, validate_record


class IntegrationError(RuntimeError):
    """Missing fixture / IO / engine-level failure -> CLI exit 1."""


class ZodValidationFailure(IntegrationError):
    """The assembled record failed the real web zod schema -> CLI exit 3."""


@dataclass(frozen=True)
class PipelineResult:
    """Everything the run produced (in memory) + where it was written."""

    scenario: str
    run_clock_iso: str
    detection_count: int
    empty: bool
    note: str | None
    candidate: dict[str, Any] | None
    zod_passed: bool | None
    zod_output: str
    bundle: dict[str, Any]
    out_paths: dict[str, Path]
    config_hashes: dict[str, str]
    evidence_hash: str | None
    candidate_id: str | None
    feature_hash: str | None


def _require(path: Path, what: str) -> None:
    if not path.exists():
        raise IntegrationError(f"missing {what}: {path}")


def _load_diffextract_config(cfg: IntegrationConfig) -> DiffExtractConfig:
    """The sibling's own config, loaded as-is (no overrides: diffextract's
    config carries no fixture paths - fixtures arrive as CLI arguments)."""
    return DiffExtractConfig.from_yaml(cfg.diffextract_config)


def _load_anomaly_config(cfg: IntegrationConfig) -> AnomalyConfig:
    """The sibling's own config with ONLY the fixtures section repointed at
    the integration-owned paths (task R2 step 3). The sibling file on disk
    is never modified; thresholds/versions come from the sibling config."""
    raw = yaml.safe_load(Path(cfg.anomaly_config).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise IntegrationError(f"anomaly config is not a mapping: {cfg.anomaly_config}")
    fixtures = dict(raw.get("fixtures") or {})
    fixtures["models_dir"] = str(cfg.anomaly_models_dir)
    fixtures["calibration_path"] = str(cfg.anomaly_calibration_path)
    fixtures["embeddings_path"] = str(cfg.anomaly_embeddings_path)
    raw["fixtures"] = fixtures
    return AnomalyConfig.from_dict(raw, base_dir=Path(cfg.anomaly_config).parent)


def _load_crossmatch_config(
    cfg: IntegrationConfig, fixture_dir: Path, scratch: Path
) -> tuple[CrossmatchConfig, str]:
    """The sibling's own config with ONLY fixture_dir repointed at the
    integration catalog fixtures. CrossmatchConfig.load resolves
    fixture_dir against the config file's directory and requires it to
    exist, so the harness materializes a patched copy under out/ (the
    sibling file is never modified).

    Returns (config, canonical hash of the sibling's ORIGINAL raw
    config). CrossmatchConfig exposes NO config_hash attribute (unlike
    the other three siblings), so the harness records the canonical
    SHA-256 of the original config via anomaly's hasher - computed
    BEFORE the fixture_dir wiring patch, hence stable across machines.
    """
    raw = yaml.safe_load(Path(cfg.crossmatch_config).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise IntegrationError(f"crossmatch config is not a mapping: {cfg.crossmatch_config}")
    original_hash = canonical_sha256(raw)
    raw["fixture_dir"] = str(fixture_dir)
    patched = scratch / "crossmatch_config.patched.yaml"
    patched.parent.mkdir(parents=True, exist_ok=True)
    patched.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return CrossmatchConfig.load(patched), original_hash


def _clean_subprocess_env() -> dict[str, str]:
    """Strip the kernel's PYTHONPATH/VIRTUAL_ENV leak (recorded pitfall:
    a cp314 numpy wheel in the inherited path breaks a 3.13 venv)."""
    return {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("PYTHON", "VIRTUAL_ENV", "CONDA"))
    }


def _run_adapter_step0(cfg: IntegrationConfig, out: Path) -> AdapterStepResult:
    """Step 0: run the replay adapter as a subprocess (wiring-override
    config under out/adapter_step0), then bridge its cutout manifest to
    diffextract ExposureInputs via diffextract's OWN loader. Only called
    when cfg.chain_entry == "adapter" (PHASE2_FITS_BRIDGE_SCOPE.md
    Option A; diffextract is never modified)."""
    if (
        cfg.adapter_config is None
        or cfg.adapter_replay_dir is None
        or cfg.adapter_venv_python is None
    ):
        raise IntegrationError(
            "chain_entry=adapter requires the adapter wiring (config load "
            "validates it; a direct dataclasses.replace must supply it)"
        )
    work = out / "adapter_step0"
    work.mkdir(parents=True, exist_ok=True)
    # Wiring override: the adapter's own config with ONLY the output paths
    # repointed under work/ (the harness convention: patch wiring keys only,
    # never thresholds). schema_path is made absolute because the patched
    # config lives outside the adapter package tree.
    src = yaml.safe_load(Path(cfg.adapter_config).read_text(encoding="utf-8"))
    if not isinstance(src, dict):
        raise IntegrationError(f"adapter config is not a mapping: {cfg.adapter_config}")
    src_base = Path(cfg.adapter_config).resolve().parent
    schema_path = src.get("schema_path")
    if isinstance(schema_path, str) and not Path(schema_path).is_absolute():
        src["schema_path"] = str((src_base / schema_path).resolve())
    src["replay_dir"] = str(cfg.adapter_replay_dir)
    src["output_dir"] = str(work / "normalized")
    src["quarantine_dir"] = str(work / "quarantine")
    src["checkpoint_path"] = str(work / "checkpoint.json")
    src["cutout_dir"] = str(work / "cutouts")
    patched = work / "adapter_config.yaml"
    patched.write_text(yaml.safe_dump(src, sort_keys=False), encoding="utf-8")

    python = Path(cfg.adapter_venv_python)
    if not python.is_file():
        raise IntegrationError(
            f"adapter venv python not found: {python} - run `uv sync` in "
            "services/ingest/rapid_replay_adapter"
        )
    proc = subprocess.run(
        [
            str(python),
            "-m",
            "rapid_replay_adapter",
            "--config",
            str(patched),
            "--reset",
            "--summary-only",
        ],
        capture_output=True,
        text=True,
        timeout=300,
        env=_clean_subprocess_env(),
    )
    if proc.returncode != 0:
        raise IntegrationError(
            f"adapter step 0 failed (exit {proc.returncode}): {proc.stderr[-400:]}"
        )
    try:
        summary = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise IntegrationError(f"adapter step 0 printed no JSON summary: {exc}") from exc
    manifest = work / "cutouts" / "cutout_manifest.json"
    if not summary.get("valid_records"):
        return AdapterStepResult(alerts=[], manifest_path=manifest)
    try:
        return load_alert_exposures(manifest)
    except AdapterBridgeError as exc:
        raise IntegrationError(f"adapter step 0 bridge failed: {exc}") from exc


def run_pipeline(
    cfg: IntegrationConfig,
    *,
    science: str | Path | None = None,
    reference_stack: str | Path | None = None,
    out_dir: str | Path | None = None,
    candidate_out: str | Path | None = None,
    compat_report_out: str | Path | None = None,
) -> PipelineResult:
    """Run the full chain (task R2). Raises IntegrationError (exit 1) for
    missing fixtures / IO / engine failures and ZodValidationFailure
    (exit 3) when the assembled record fails the real web zod schema."""
    science_path = Path(science) if science is not None else cfg.science
    stack_path = Path(reference_stack) if reference_stack is not None else cfg.reference_stack
    _require(science_path, "science fixture (task R4: exit 1)")
    _require(stack_path, "reference stack directory")
    _require(cfg.diffextract_config, "diffextract config")
    _require(cfg.anomaly_config, "anomaly config")
    _require(cfg.crossmatch_config, "crossmatch config")
    _require(cfg.triage_config, "triage config")
    _require(cfg.avsc_schema, "vendored avsc schema")

    out = Path(out_dir) if out_dir is not None else cfg.outputs_dir
    out.mkdir(parents=True, exist_ok=True)
    run_clock_iso = cfg.run_clock.isoformat().replace("+00:00", "Z")

    # Explicit CLI overrides (task R4) win over the config output names.
    candidate_path = (
        Path(candidate_out) if candidate_out is not None else out / cfg.candidate_out.name
    )
    compat_path = (
        Path(compat_report_out)
        if compat_report_out is not None
        else out / cfg.compat_report_out.name
    )
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    compat_path.parent.mkdir(parents=True, exist_ok=True)
    xm_candidate_path = out / cfg.crossmatch_candidate_out.name
    triage_candidate_path = out / cfg.triage_candidate_out.name
    triage_crossmatch_path = out / cfg.triage_crossmatch_out.name

    # ---- step 0 (optional): adapter -> diffextract FITS bridge -----------
    # chain_entry == "adapter": run the replay adapter as a subprocess and
    # feed diffextract from its FITS cutouts via diffextract's OWN loader
    # (PHASE2_FITS_BRIDGE_SCOPE.md Option A; diffextract is never modified).
    # The baseline (diffextract_fixture) path is unchanged below.
    step0_note: str | None = None
    adapter_mode = cfg.chain_entry == "adapter"
    step0_alerts = []
    if adapter_mode:
        step0 = _run_adapter_step0(cfg, out)
        step0_alerts = step0.alerts
        if step0_alerts:
            step0_note = (
                f"chain_entry=adapter: {len(step0_alerts)} alert(s) replayed; "
                "the first alert's cutouts fed diffextract"
            )
        else:
            step0_note = "chain_entry=adapter: no valid alerts - empty chain"

    # ---- step 1: diffextract on the real fixtures ----------------------
    dxcfg = _load_diffextract_config(cfg)
    if adapter_mode and not step0_alerts:
        # No valid alerts: nothing to extract; the clean/empty path below
        # documents the outcome (zod skipped, exit 0).
        detections = []
    else:
        if adapter_mode:
            # Phase 1: one detection per candidate (deferred-8) - the first
            # alert's paired science+reference cutouts feed diffextract.
            science_exposure = step0_alerts[0].science
            stack = [step0_alerts[0].reference]
        else:
            science_exposure = fixture_images.load_exposure(science_path)
            stack = fixture_images.load_reference_stack(stack_path)
        extraction = run_diffextract(
            science_exposure,
            dxcfg,
            stack=stack,
            avsc_path=cfg.avsc_schema,  # diffextract's OWN Avro validation (R2.1)
        )
        if extraction.region_rejected:
            raise IntegrationError(
                f"diffextract rejected the region ({extraction.rejection_reason}) - "
                "science/stack fixtures are incompatible"
            )
        detections = list(extraction.detections)

    config_hashes = {"diffextract": dxcfg.config_hash}

    # ---- clean.fits path: zero detections (documented outcome, R5) -----
    if not detections:
        note = (
            "zero detections on this fixture: the chain completed with an "
            "empty candidate list (documented clean-path outcome, task R5); "
            "zod validation skipped because there is no record to validate"
        )
        if step0_note:
            note = f"{note} [{step0_note}]"
        bundle: dict[str, Any] = {
            "scenario": cfg.scenario,
            "run_clock": run_clock_iso,
            "science": str(science_path),
            "reference_stack": str(stack_path),
            "detection_count": 0,
            "detections": [],
            "candidates": [],
            "note": note,
        }
        report = build_report(
            scenario=cfg.scenario,
            config_hashes=config_hashes,
            empty_run=True,
        )
        candidate_path.write_text(
            json.dumps(bundle, indent=2) + "\n", encoding="utf-8"
        )
        compat_path.write_text(render_markdown(report), encoding="utf-8")
        return PipelineResult(
            scenario=cfg.scenario,
            run_clock_iso=run_clock_iso,
            detection_count=0,
            empty=True,
            note=note,
            candidate=None,
            zod_passed=None,
            zod_output="skipped: no candidate record (zero detections)",
            bundle=bundle,
            out_paths={
                "candidate": candidate_path,
                "compatibility_report": compat_path,
            },
            config_hashes=config_hashes,
            evidence_hash=None,
            candidate_id=None,
            feature_hash=None,
        )

    record = detections[0]  # primary detection (single-detection chain; TODO.md)
    candidate_id = to_crossmatch.candidate_id_for(record.detection_id)

    # ---- step 5a: catalog fixtures for this candidate id ---------------
    missing = to_crossmatch.ensure_catalog_fixtures(candidate_id, cfg.catalog_dir)
    if missing:
        # The committed fixture set does not cover this candidate id (e.g.
        # a different science fixture): the bridge materializes the
        # scenario fixtures for the runtime id into out/catalogs (task R2
        # step 5 - the bridge WRITES integration-owned catalog fixtures).
        catalog_dir = out / "catalogs"
        to_crossmatch.materialize_catalog_fixtures(
            candidate_id, catalog_dir, retrieved_at=run_clock_iso
        )
    else:
        catalog_dir = cfg.catalog_dir

    # ---- steps 2-3: bridge to anomaly + model fixtures -----------------
    anomaly_cfg = _load_anomaly_config(cfg)
    detection_input = diff_to_anomaly.build_detection_input(record, cfg.lightcurve_template)
    feature_hash = diff_to_anomaly.compute_bridge_feature_hash(
        record, detection_input.features, anomaly_cfg
    )
    anomaly_models.write_model_fixtures(
        anomaly_cfg.models_dir,
        feature_hash,
        anomaly_cfg.model_versions.to_dict(),
    )
    anomaly_models.write_embeddings(
        anomaly_cfg.embeddings_path, feature_hash, detection_input.features,
        record.detection_id,
    )
    config_hashes["anomaly"] = anomaly_cfg.config_hash

    # ---- step 4: anomaly engine -> ScoreResult --------------------------
    score = AnomalyEngine(anomaly_cfg).score(detection_input)
    if score.abstained:
        raise IntegrationError(
            f"anomaly engine abstained: {score.abstain_reason} - the scenario "
            "requires a scored run (check the injected model fixtures)"
        )
    if score.real_probability is None or score.anomaly_score is None:
        raise IntegrationError(
            "anomaly ScoreResult carries no scores despite abstained=False"
        )

    # ---- steps 5-6: crossmatch ------------------------------------------
    xcfg, xm_config_hash = _load_crossmatch_config(cfg, catalog_dir, out)
    config_hashes["crossmatch"] = xm_config_hash
    xm_candidate = to_crossmatch.build_crossmatch_candidate_record(record, score)
    to_crossmatch.write_candidate_json(xm_candidate_path, xm_candidate)
    xm_input = load_crossmatch_candidate(xm_candidate_path)  # sibling's OWN loader
    xm_result = crossmatch_candidate(xm_input, xcfg)

    # ---- step 7: triage --------------------------------------------------
    tcfg = load_triage_config(cfg.triage_config)
    config_hashes["triage"] = tcfg.config_hash
    evidence_hash = to_candidate.compute_evidence_hash(
        record=record, score_result=score, crossmatch_result=xm_result
    )
    triage_candidate = to_triage.build_triage_candidate(
        candidate_id=candidate_id,
        record=record,
        score_result=score,
        evidence_hash=evidence_hash,
        run_clock_iso=run_clock_iso,
    )
    triage_crossmatch = to_triage.build_triage_crossmatch(xm_result)
    to_triage.write_json(triage_candidate_path, triage_candidate)
    to_triage.write_json(triage_crossmatch_path, triage_crossmatch)
    triage_cand = load_triage_candidate(triage_candidate_path)  # sibling's OWN loader
    triage_xm = load_triage_crossmatch(triage_crossmatch_path)
    decision = decide_triage(triage_cand, triage_xm, tcfg, now=cfg.run_clock)

    # ---- step 8: assemble the section 4.5 candidate record ---------------
    candidate_record = to_candidate.assemble_candidate_record(
        record=record,
        score_result=score,
        crossmatch_result=xm_result,
        decision=decision,
        candidate_id=candidate_id,
        run_id=extraction.run_id,
        evidence_hash=evidence_hash,
        run_clock_iso=run_clock_iso,
        module_config_hashes=dict(config_hashes),
        integration_config_hash=cfg.config_hash,
    )
    config_hashes["integration"] = cfg.config_hash

    # ---- step 9: zod validation against the REAL web schema --------------
    bundle = {
        "scenario": cfg.scenario,
        "run_clock": run_clock_iso,
        "science": str(science_path),
        "reference_stack": str(stack_path),
        "candidate_id": candidate_id,
        "feature_hash": feature_hash,
        "evidence_hash": evidence_hash,
        "detection_count": len(detections),
        "detections": [d.to_dict() for d in detections],
        "candidate": candidate_record,
        "score": asdict(score),
        "crossmatch_result": xm_result.to_dict(),
        "triage": decision.to_dict(),
        "config_hashes": dict(config_hashes),
    }
    candidate_path.write_text(
        json.dumps(bundle, indent=2) + "\n", encoding="utf-8"
    )
    try:
        zod = validate_record(candidate_path, cfg)
    except NodeToolchainUnavailable as exc:
        raise IntegrationError(str(exc)) from exc
    if not zod.passed:
        raise ZodValidationFailure(
            f"assembled candidate record failed the real web zod schema "
            f"(exit {zod.exit_code}):\n{zod.output}"
        )
    bundle["zod_validation"] = {
        "passed": zod.passed,
        "exit_code": zod.exit_code,
        "command": list(zod.command),
        "output": zod.output,
    }
    candidate_path.write_text(
        json.dumps(bundle, indent=2) + "\n", encoding="utf-8"
    )

    # ---- step 10: compatibility report ------------------------------------
    report = build_report(
        scenario=cfg.scenario,
        config_hashes=config_hashes,
        record=record,
        score=score,
        xmatch=xm_result,
        decision=decision,
        candidate_record=candidate_record,
    )
    compat_path.write_text(render_markdown(report), encoding="utf-8")

    return PipelineResult(
        scenario=cfg.scenario,
        run_clock_iso=run_clock_iso,
        detection_count=len(detections),
        empty=False,
        note=None,
        candidate=candidate_record,
        zod_passed=zod.passed,
        zod_output=zod.output,
        bundle=bundle,
        out_paths={
            "candidate": candidate_path,
            "compatibility_report": compat_path,
            "crossmatch_candidate": xm_candidate_path,
            "triage_candidate": triage_candidate_path,
            "triage_crossmatch": triage_crossmatch_path,
        },
        config_hashes=dict(config_hashes),
        evidence_hash=evidence_hash,
        candidate_id=candidate_id,
        feature_hash=feature_hash,
    )

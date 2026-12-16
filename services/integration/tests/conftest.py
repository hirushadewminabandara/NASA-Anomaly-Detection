"""Shared fixtures (task R5).

The session-scoped ``pipeline_result`` fixture runs the full chain ONCE
(the diffextract stage alone takes ~30-60 s on the real FITS fixtures)
and every e2e/compatibility test asserts against its artifacts.

Zod validation availability (task R9): tests that need the Node/tsx
toolchain skip with a clear reason ONLY when services/web/node_modules
is genuinely absent - never silently.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from anomaly.models import (
    AbstainReason,
    EmbeddingNeighbor,
    ModelVersions,
    PriorityInputsBlock,
    ScoreResult,
)
from crossmatch.config import CrossmatchConfig
from crossmatch.engine import crossmatch_candidate
from crossmatch.engine import load_candidate as load_crossmatch_candidate
from diffextract.models import (
    DetectionRecord,
    PhotometryBlock,
    PositionCovariance,
    ShapeBlock,
)
from triage.config import load_config as load_triage_config
from triage.engine import decide as decide_triage
from triage.models import load_candidate as load_triage_candidate
from triage.models import load_crossmatch as load_triage_crossmatch

from integration.bridges import to_crossmatch, to_triage
from integration.bridges.to_candidate import assemble_candidate_record, compute_evidence_hash
from integration.config import IntegrationConfig, load_config
from integration.pipeline import PipelineResult, run_pipeline
from integration.validate_zod import validate_record

INTEGRATION_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = INTEGRATION_ROOT / "config.example.yaml"
WEB_NODE_MODULES = INTEGRATION_ROOT.parent / "web" / "node_modules"


@pytest.fixture(scope="session")
def integration_root() -> Path:
    return INTEGRATION_ROOT


@pytest.fixture(scope="session")
def config_path() -> Path:
    return CONFIG_PATH


@pytest.fixture(scope="session")
def cfg(config_path: Path) -> IntegrationConfig:
    return load_config(config_path)


@pytest.fixture(scope="session")
def zod_toolchain_available() -> bool:
    """True when the web tsx toolchain exists on disk."""
    tsx = WEB_NODE_MODULES / "tsx" / "dist" / "cli.mjs"
    zod = WEB_NODE_MODULES / "zod"
    return tsx.is_file() and zod.is_dir()


@pytest.fixture(scope="session")
def require_zod(zod_toolchain_available: bool) -> bool:
    if not zod_toolchain_available:
        pytest.skip(
            "services/web/node_modules absent (tsx/zod) - run `npm install` "
            "in services/web first (task R9: never silently skip)"
        )
    return True


@pytest.fixture(scope="session")
def pipeline_result(cfg: IntegrationConfig, tmp_path_factory) -> PipelineResult:
    """One full chain run on the real fixtures (injected.fits + stack_5)."""
    out_dir = tmp_path_factory.mktemp("integration_out")
    return run_pipeline(cfg, out_dir=out_dir)


@pytest.fixture(scope="session")
def ground_truth(cfg: IntegrationConfig) -> dict:
    return json.loads(cfg.ground_truth.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Stress-scenario support (task R2/R3: catalog-completeness + concurrency/
# recovery). The detection + score are REUSED from the session pipeline run
# (diffextract/anomaly already ran on injected.fits); each scenario re-runs
# crossmatch (against the committed scenario fixtures under
# fixtures/catalogs/<name>/), triage, record assembly and the REAL web zod
# validation. Triage input evidence fields can be overridden to exercise
# the Appendix B.1 cap paths.
# ---------------------------------------------------------------------------


def reconstruct_detection(d: dict[str, Any]) -> DetectionRecord:
    """Rebuild a DetectionRecord from its bundle dict (to_dict output).

    The dataclass does not type-check at runtime, so the nested blocks are
    rebuilt explicitly - never guessed field names (exact shapes read from
    diffextract/models.py).
    """
    return DetectionRecord(
        **{
            **d,
            "position_covariance": PositionCovariance(**d["position_covariance"]),
            "photometry": PhotometryBlock(**d["photometry"]),
            "shape": ShapeBlock(**d["shape"]),
            "quality_flags": tuple(d["quality_flags"]),
        }
    )


def reconstruct_score(d: dict[str, Any]) -> ScoreResult:
    """Rebuild a ScoreResult from its bundle dict (asdict output)."""
    kwargs = dict(d)
    if d.get("model_versions"):
        kwargs["model_versions"] = ModelVersions(**d["model_versions"])
    if d.get("priority_inputs"):
        kwargs["priority_inputs"] = PriorityInputsBlock(**d["priority_inputs"])
    if d.get("conformal_set") is not None:
        kwargs["conformal_set"] = tuple(d["conformal_set"])
    if d.get("neighbors"):
        kwargs["neighbors"] = tuple(EmbeddingNeighbor(**n) for n in d["neighbors"])
    if d.get("abstain_reason"):
        kwargs["abstain_reason"] = AbstainReason(d["abstain_reason"])
    return ScoreResult(**kwargs)


@dataclass(frozen=True)
class ScenarioArtifacts:
    """One stress-scenario run: crossmatch -> triage -> record -> zod."""

    name: str
    xm_result: Any  # crossmatch.engine.CrossMatchResult
    decision: Any  # triage.engine.TriageDecision
    record: dict[str, Any]  # assembled section 4.5 record
    evidence_hash: str
    zod_passed: bool
    zod_output: str
    triage_candidate_path: Path
    triage_crossmatch_path: Path


@pytest.fixture
def scenario_runner(
    cfg: IntegrationConfig,
    pipeline_result: PipelineResult,
    tmp_path: Path,
):
    """Factory for catalog stress scenarios (task R2/R3).

    ``name`` selects the committed fixture directory
    ``fixtures/catalogs/<name>/`` (same deterministic candidate_id key as
    the no_match scenario). ``evidence_retry_count`` / ``evidence_age_hours``
    exercise the B.1 caps; ``candidate_evidence_state`` /
    ``crossmatch_evidence_state`` override the triage inputs (the latter
    only for the synthetic terminal-path test - the real crossmatch never
    emits EVIDENCE_STALE; Appendix B.1 owns that state).
    """
    bundle = pipeline_result.bundle
    candidate_id = bundle["candidate_id"]
    # The bundle carries no provenance block; the run_id lives in the
    # assembled record's provenance (section 4.5), which is exactly the
    # value the record bridge consumes. The stress scenarios require a
    # non-empty scored run (the session pipeline pins one detection).
    assert pipeline_result.candidate is not None, "session pipeline produced no candidate"
    run_id = pipeline_result.candidate["provenance"]["run_id"]
    run_clock_iso = pipeline_result.run_clock_iso
    run_clock = cfg.run_clock
    module_config_hashes = dict(bundle["config_hashes"])
    record = reconstruct_detection(bundle["detections"][0])
    score = reconstruct_score(bundle["score"])
    triage_cfg = load_triage_config(cfg.triage_config)
    xmatch_template = yaml.safe_load(Path(cfg.crossmatch_config).read_text(encoding="utf-8"))

    def run(
        name: str,
        *,
        evidence_retry_count: int = 0,
        evidence_age_hours: float = 0.0,
        candidate_evidence_state: str | None = None,
        crossmatch_evidence_state: str | None = None,
    ) -> ScenarioArtifacts:
        scen_dir = Path(cfg.catalog_dir).parent / name
        missing = to_crossmatch.ensure_catalog_fixtures(candidate_id, scen_dir)
        if missing:
            raise FileNotFoundError(
                f"scenario {name!r}: missing catalog fixtures for {missing} in {scen_dir}"
            )

        # crossmatch: the sibling's own config with ONLY fixture_dir repointed
        # (wiring override - no threshold is redefined, task R6).
        raw = dict(xmatch_template)
        raw["fixture_dir"] = str(scen_dir)
        xcfg_path = tmp_path / f"{name}.crossmatch.yaml"
        xcfg_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        xcfg = CrossmatchConfig.load(xcfg_path)
        xm_candidate = to_crossmatch.build_crossmatch_candidate_record(record, score)
        xm_candidate_path = to_crossmatch.write_candidate_json(
            tmp_path / f"{name}.xm_candidate.json", xm_candidate
        )
        xm_result = crossmatch_candidate(load_crossmatch_candidate(xm_candidate_path), xcfg)

        evidence_hash = compute_evidence_hash(
            record=record, score_result=score, crossmatch_result=xm_result
        )
        triage_candidate = to_triage.build_triage_candidate(
            candidate_id=candidate_id,
            record=record,
            score_result=score,
            evidence_hash=evidence_hash,
            run_clock_iso=run_clock_iso,
        )
        # Scenario overrides for the B.1 cap paths (Phase 1 section 4.2
        # fields on the triage candidate record):
        state = candidate_evidence_state or xm_result.evidence_state.value
        triage_candidate["evidence_state"] = state
        triage_candidate["evidence_complete"] = state == "COMPLETE"
        triage_candidate["evidence_retry_count"] = evidence_retry_count
        triage_candidate["evidence_last_attempt_at"] = (
            run_clock - timedelta(hours=evidence_age_hours)
        ).isoformat().replace("+00:00", "Z")
        tc_path = to_triage.write_json(
            tmp_path / f"{name}.triage_candidate.json", triage_candidate
        )

        triage_crossmatch = to_triage.build_triage_crossmatch(xm_result)
        if crossmatch_evidence_state is not None:
            triage_crossmatch["evidence_state"] = crossmatch_evidence_state
        tx_path = to_triage.write_json(
            tmp_path / f"{name}.triage_crossmatch.json", triage_crossmatch
        )

        decision = decide_triage(
            load_triage_candidate(tc_path),
            load_triage_crossmatch(tx_path),
            triage_cfg,
            now=run_clock,
        )
        record_out = assemble_candidate_record(
            record=record,
            score_result=score,
            crossmatch_result=xm_result,
            decision=decision,
            candidate_id=candidate_id,
            run_id=run_id,
            evidence_hash=evidence_hash,
            run_clock_iso=run_clock_iso,
            module_config_hashes=module_config_hashes,
            integration_config_hash=cfg.config_hash,
        )
        rec_path = tmp_path / f"{name}.record.json"
        rec_path.write_text(json.dumps(record_out, indent=2) + "\n", encoding="utf-8")
        zod = validate_record(rec_path, cfg)
        return ScenarioArtifacts(
            name=name,
            xm_result=xm_result,
            decision=decision,
            record=record_out,
            evidence_hash=evidence_hash,
            zod_passed=zod.passed,
            zod_output=zod.output,
            triage_candidate_path=tc_path,
            triage_crossmatch_path=tx_path,
        )

    return run

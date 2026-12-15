"""Scoring-chain orchestration (task R10).

Chain: feature_hash -> models -> scoring -> calibration -> flags ->
priority_inputs -> abstain -> emit.

Abstention policy (task R6, parent section 3.4): on CORRUPT_TENSOR,
DISTRIBUTION_SHIFT, MODEL_MISMATCH or INSUFFICIENT_INPUT the engine
emits a ScoreResult with abstained=True and the reason, preserving
model_versions and (when computable) feature_hash and config_hash. No
scores, conformal set, neighbors or derived flags are emitted on an
abstained run. CORRUPT_TENSOR is the one exception where feature_hash
is None: NaN/Inf cannot enter a canonical payload (Appendix B.3).

Deployment errors (missing/invalid fixtures, invalid calibration set,
invalid embedding fixture, contract-violating model output) are NOT
abstentions - they raise documented exceptions; the CLI exits 1.
"""

from __future__ import annotations

from anomaly import abstain, calibration, embeddings, flags, scoring
from anomaly.adapters import FixtureAnomalyModel, FixtureOODModel, FixtureRealBogusModel
from anomaly.config import AnomalyConfig
from anomaly.feature_hash import CanonicalizationError, compute_feature_hash
from anomaly.models import (
    AbstainReason,
    DetectionInput,
    ModelVersions,
    ScoreResult,
)
from anomaly.priority_inputs import resolve_priority_inputs


class AnomalyEngine:
    """Scores one DetectionInput per the configured, pinned chain."""

    def __init__(self, config: AnomalyConfig) -> None:
        self.config = config

    # ------------------------------------------------------------------
    def score(self, detection: DetectionInput) -> ScoreResult:
        cfg = self.config
        pinned = cfg.model_versions.to_dict()

        # Step 1 - feature hash (task R4). Non-finite features are a
        # corrupt tensor: no canonical payload exists, hash is None.
        corrupt = abstain.check_corrupt_tensor(detection.features)
        if corrupt is not None:
            # model_versions and config_hash are still preserved (task
            # R6); only feature_hash is undefined (NaN cannot be
            # canonicalized - Appendix B.3, recorded in TODO.md).
            return self._abstain(
                detection.detection_id, None, AbstainReason.CORRUPT_TENSOR, cfg.model_versions
            )
        try:
            feature_hash = compute_feature_hash(
                detection_id=detection.detection_id,
                features=detection.features,
                model_versions=pinned,
                schema_version=cfg.schema_version,
                numeric_rule_version=cfg.numeric_rule_version,
            )
        except CanonicalizationError:
            return self._abstain(
                detection.detection_id, None, AbstainReason.CORRUPT_TENSOR, cfg.model_versions
            )

        # Step 2 - pre-model abstention checks (task R6).
        missing_groups = abstain.check_insufficient_input(
            detection.features, cfg.required_feature_groups
        )
        if missing_groups:
            return self._abstain(
                detection.detection_id,
                feature_hash,
                AbstainReason.INSUFFICIENT_INPUT,
                cfg.model_versions,
            )
        # Feature-vector schema failures that are neither NaN/Inf (above)
        # nor whole missing groups (INSUFFICIENT_INPUT): wrong-shape
        # groups, missing or non-numeric bounded features ->
        # CORRUPT_TENSOR (task R6). The hash is computable here (no NaN
        # reached the payload), so it is preserved.
        schema_corrupt = abstain.check_feature_schema(
            detection.features, cfg.required_feature_groups, cfg.feature_bounds
        )
        if schema_corrupt is not None:
            return self._abstain(
                detection.detection_id,
                feature_hash,
                schema_corrupt,
                cfg.model_versions,
            )
        shifted = abstain.check_distribution_shift(detection.features, cfg.feature_bounds)
        if shifted:
            return self._abstain(
                detection.detection_id,
                feature_hash,
                AbstainReason.DISTRIBUTION_SHIFT,
                cfg.model_versions,
            )

        # Step 3 - models (one versioned model per task, spec section 3).
        realbogus = FixtureRealBogusModel(cfg.models_dir, feature_hash).score(
            detection.features
        )
        anomaly = FixtureAnomalyModel(cfg.models_dir, feature_hash).score(
            detection.features
        )
        ood = FixtureOODModel(cfg.models_dir, feature_hash).score(detection.features)

        # Step 4 - model mismatch check (task R6, AC7): the adapters
        # report their fixtures' own versions; any difference from the
        # pinned versions abstains the run.
        reported = {
            "real_bogus": realbogus.model_version,
            "anomaly": anomaly.model_version,
            "ood": ood.model_version,
        }
        mismatched = abstain.check_model_mismatch(reported, pinned)
        if mismatched:
            return self._abstain(
                detection.detection_id,
                feature_hash,
                AbstainReason.MODEL_MISMATCH,
                cfg.model_versions,
            )

        # Step 5 - scoring: validate contract, build uncertainty block.
        scoring.validate_results(realbogus, anomaly, ood)
        uncertainty = scoring.uncertainty_block(realbogus, anomaly, ood)

        # Step 6 - calibration (task R3): split conformal over the
        # fixture calibration set for real_probability.
        points = calibration.load_calibration_fixture(cfg.calibration_path)
        conformal = calibration.calibrate(realbogus.score, points, cfg.calibration_alpha)

        # Step 7 - embedding reference and neighbors (task R5).
        refs = embeddings.load_embedding_fixture(cfg.embeddings_path)
        raw_embed_path = str(cfg.raw["fixtures"]["embeddings_path"])
        uri = embeddings.embedding_reference_uri(raw_embed_path, feature_hash)
        neighbors = embeddings.nearest_neighbors(feature_hash, refs, cfg.top_k)

        # Step 8 - flags (tasks R7, R8) and priority inputs (task R9).
        known_but_anomalous = flags.known_but_anomalous(
            detection.crossmatch_result,
            anomaly.score,
            known_probability_min=cfg.known_probability_min,
            anomaly_min=cfg.anomaly_min,
        )
        crowded = flags.crowded_field_ambiguity(
            detection.local_density, cfg.density_threshold
        )
        prio, prio_source = resolve_priority_inputs(detection, cfg)

        # Emit (task R10).
        return ScoreResult(
            detection_id=detection.detection_id,
            feature_hash=feature_hash,
            score_semantics_version=cfg.score_semantics_version,
            model_versions=cfg.model_versions,
            real_probability=realbogus.score,
            anomaly_score=anomaly.score,
            ood_score=ood.score,
            uncertainty=uncertainty,
            conformal_set=conformal.conformal_set,
            embedding_reference_uri=uri,
            neighbors=neighbors,
            known_but_anomalous=known_but_anomalous,
            crowded_field_ambiguity=crowded,
            priority_inputs=prio,
            abstained=False,
            abstain_reason=None,
            config_hash=cfg.config_hash,
            priority_input_source=prio_source,
        )

    # ------------------------------------------------------------------
    def _abstain(
        self,
        detection_id: str,
        feature_hash: str | None,
        reason: AbstainReason,
        model_versions: ModelVersions | None,
    ) -> ScoreResult:
        cfg = self.config
        return ScoreResult(
            detection_id=detection_id,
            feature_hash=feature_hash,
            score_semantics_version=cfg.score_semantics_version,
            model_versions=model_versions,
            real_probability=None,
            anomaly_score=None,
            ood_score=None,
            uncertainty={},
            conformal_set=None,
            embedding_reference_uri=None,
            neighbors=(),
            known_but_anomalous=False,
            crowded_field_ambiguity=None,
            priority_inputs=None,
            abstained=True,
            abstain_reason=reason,
            config_hash=cfg.config_hash,
        )
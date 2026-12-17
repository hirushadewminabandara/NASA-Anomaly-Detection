"""Vetting classifier scaffold (parent §3.8 item 7, scope D7).

FIXTURE-BACKED DETERMINISTIC SCAFFOLD - NO ML TRAINING (same discipline as the
anomaly module). Maps the vetting metrics to a disposition, a
``P(PLANET_CANDIDATE)``, and an abstain reason. Automatic escalation requires
``P >= 0.80`` AND all hard gates passed; human confirmation remains mandatory
regardless (§3.8 item 7).

The score->probability mapping and the rejection precedence are PROVISIONAL
scaffold logic (recorded in TODO.md pending calibration); the §3.8-fixed
thresholds (P >= 0.80, the Z_oe / secondary / centroid bands) come from config.
Labels: PLANET_CANDIDATE / ECLIPSING_BINARY / BACKGROUND_EB /
STELLAR_VARIABILITY / INSTRUMENTAL, plus INCOMPLETE_EVIDENCE / UNKNOWN for
containment (§4.8 VettingDisposition).
"""

from __future__ import annotations

from .config import ClassifierConfig, VettingConfig
from .models import (
    BLSResult,
    DISPOSITION_BACKGROUND_EB,
    DISPOSITION_ECLIPSING_BINARY,
    DISPOSITION_INCOMPLETE_EVIDENCE,
    DISPOSITION_INSTRUMENTAL,
    DISPOSITION_PLANET_CANDIDATE,
    DISPOSITION_STELLAR_VARIABILITY,
    DISPOSITION_UNKNOWN,
    VettingMetrics,
    VettingResult,
)

# --- provisional score weights (TODO.md pending calibration) ---
_BASE = 0.50
_W_DETECT = 0.35          # all BLS gates passed
_W_DETECT_FAIL = 0.20
_PEN_ZOE_REVIEW = 0.15    # 3 <= Z_oe <= 5
_PEN_ZOE_REJECT = 0.30    # Z_oe > 5
_PEN_SECONDARY = 0.40     # secondary eclipse > 5
_PEN_VSHAPE = 0.20
_PEN_CENTROID_AMBIG = 0.15
_PEN_CENTROID_REJECT = 0.30
_PEN_CONTAM = 0.10
_PEN_VARIABILITY = 0.35
# [PROVISIONAL] out-of-transit scatter / depth above which variability dominates
_VARIABILITY_DOMINANT = 2.0


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def planet_candidate_probability(
    metrics: VettingMetrics, bls: BLSResult, vconfig: VettingConfig
) -> float:
    """Deterministic provisional score in [0, 1]."""
    score = _BASE
    if bls.passed_gates:
        score += _W_DETECT
    else:
        score -= _W_DETECT_FAIL

    z_oe = metrics.odd_even_significance
    if z_oe is not None:
        if z_oe > vconfig.odd_even_review:
            score -= _PEN_ZOE_REJECT
        elif z_oe > vconfig.odd_even_pass:
            score -= _PEN_ZOE_REVIEW

    sec = metrics.secondary_eclipse_significance
    if sec is not None and sec > vconfig.secondary_eclipse_reject:
        score -= _PEN_SECONDARY

    if metrics.vshape_flag:
        score -= _PEN_VSHAPE

    c = metrics.centroid
    if c is not None and c.available and c.z_centroid is not None:
        if c.z_centroid > vconfig.centroid_ambiguous:
            score -= _PEN_CENTROID_REJECT
        elif c.z_centroid > vconfig.centroid_pass:
            score -= _PEN_CENTROID_AMBIG

    cont = metrics.contamination_ratio
    if cont is not None and cont > vconfig.contamination_ratio_flag:
        score -= _PEN_CONTAM

    var = metrics.variability_ratio
    if var is not None and var > _VARIABILITY_DOMINANT:
        score -= _PEN_VARIABILITY

    return round(_clamp(score), 4)


def classify(
    metrics: VettingMetrics,
    bls: BLSResult,
    vconfig: VettingConfig,
    cconfig: ClassifierConfig,
    hard_gates_passed: bool,
) -> VettingResult:
    """Map vetting metrics -> disposition + probability + abstain reason."""
    p = planet_candidate_probability(metrics, bls, vconfig)
    z_oe = metrics.odd_even_significance
    sec = metrics.secondary_eclipse_significance
    c = metrics.centroid
    var = metrics.variability_ratio
    quality_ok = bool(bls.gate_detail.get("quality", True))
    centroid_method = c.centroid_method if (c is not None and c.available) else "unavailable"

    disposition: str
    abstain: str | None

    gate_detail = bls.gate_detail
    detection_ok = (
        bool(gate_detail.get("sde"))
        and bool(gate_detail.get("depth_snr"))
        and bool(gate_detail.get("transits"))
    )

    if not detection_ok:
        # No valid transit detection (SDE / depth-SNR / transit-count gate
        # failed): the vetting metrics are not meaningful, so abstain rather
        # than EB-classify a noise fit.
        disposition, abstain = DISPOSITION_UNKNOWN, "BLS_GATES_FAILED"
    elif not quality_ok:
        disposition, abstain = DISPOSITION_INSTRUMENTAL, None
    elif c is not None and c.available and c.z_centroid is not None and c.z_centroid > vconfig.centroid_ambiguous:
        # Off-target photocenter: decisive regardless of variability.
        disposition, abstain = DISPOSITION_BACKGROUND_EB, None
    elif var is not None and var > _VARIABILITY_DOMINANT:
        # Out-of-transit scatter dominates the dip depth: odd/even and
        # secondary statistics are unreliable on such a curve, so variability
        # takes precedence over the EB shapes (provisional ordering, TODO.md).
        disposition, abstain = DISPOSITION_STELLAR_VARIABILITY, None
    elif sec is not None and sec > vconfig.secondary_eclipse_reject:
        disposition, abstain = DISPOSITION_ECLIPSING_BINARY, None
    elif z_oe is not None and z_oe > vconfig.odd_even_review:
        disposition, abstain = DISPOSITION_ECLIPSING_BINARY, None
    elif p >= cconfig.p_planet_candidate_threshold and hard_gates_passed:
        disposition, abstain = DISPOSITION_PLANET_CANDIDATE, None
    elif c is None or not c.available:
        disposition, abstain = DISPOSITION_INCOMPLETE_EVIDENCE, "CENTROID_UNAVAILABLE"
    elif z_oe is not None and vconfig.odd_even_pass <= z_oe <= vconfig.odd_even_review:
        disposition, abstain = DISPOSITION_UNKNOWN, "ODD_EVEN_REVIEW"
    else:
        disposition, abstain = DISPOSITION_UNKNOWN, "LOW_PROBABILITY"

    return VettingResult(
        disposition=disposition,
        planet_candidate_probability=p,
        hard_gates_passed=hard_gates_passed,
        metrics=metrics,
        abstain_reason=abstain,
        model_version=cconfig.model_version,
        centroid_method=centroid_method,
    )
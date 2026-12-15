"""Policy configuration loading and validation (task R1, Appendix B.6).

Every weight, tier boundary, penalty, exploration rate, stale cap, and the
gate state come from the config file - nothing is hardcoded here (R12, and
parent section 3.4: "no silent threshold defaults after config failure").
Missing or invalid values raise ConfigValidationError listing every problem
at once.

Appendix B.6 requirements enforced at load:

- The six priority weights sum to 1.0 within 1e-9.
- ``policy_version`` and ``calibration_owner`` are required, recorded fields.
- Gate state is explicit (ON | OFF).
- Gate OFF requires at least two distinct ``pi_admin`` approval records plus
  a written reason.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from triage.audit import canonical_sha256

WEIGHT_KEYS = ("anomaly", "class_utility", "rarity", "urgency", "feasibility", "evidence_quality")
WEIGHT_SUM_TOLERANCE = 1e-9
GATE_STATES = ("ON", "OFF")
PI_ADMIN_ROLE = "pi_admin"
MIN_PI_ADMIN_APPROVALS = 2


class ConfigValidationError(ValueError):
    """Raised when the policy config is missing or invalid (R1)."""


@dataclass(frozen=True)
class GateApproval:
    actor: str
    role: str
    approved_at: str


@dataclass(frozen=True)
class Weights:
    anomaly: float
    class_utility: float
    rarity: float
    urgency: float
    feasibility: float
    evidence_quality: float

    def as_dict(self) -> dict[str, float]:
        return {
            "anomaly": self.anomaly,
            "class_utility": self.class_utility,
            "rarity": self.rarity,
            "urgency": self.urgency,
            "feasibility": self.feasibility,
            "evidence_quality": self.evidence_quality,
        }


@dataclass(frozen=True)
class QueueBoundaries:
    p0: float
    p1: float
    p2: float


@dataclass(frozen=True)
class IdentityTierBoundaries:
    confirmed: float
    probable: float
    ambiguous: float


@dataclass(frozen=True)
class ExplorationConfig:
    review_rate: float
    auto_reject_rate: float
    seed: int


@dataclass(frozen=True)
class StaleCaps:
    max_attempts: int
    max_age_hours: float


@dataclass(frozen=True)
class Penalties:
    low_real_probability: float
    real_probability_floor: float
    artifact_threshold: float
    incomplete_coverage: float
    coverage_utility_floor: float
    stale_evidence: float
    crowded_field: float
    sso_screen_unavailable: float


@dataclass(frozen=True)
class EligibilityThresholds:
    """Parent section 3.7 automated eligibility conditions (condition 6 is
    the human gate and is enforced by the gate module, not by thresholds)."""

    known_posterior_max: float
    real_probability_min: float
    coverage_utility_min: float
    min_independent_exposures: int
    min_snr_per_exposure: float
    min_combined_snr: float


@dataclass(frozen=True)
class TriageConfig:
    policy_version: str
    calibration_owner: str
    weights: Weights
    auto_close_threshold: float
    queue_boundaries: QueueBoundaries
    identity_tier_boundaries: IdentityTierBoundaries
    exploration: ExplorationConfig
    stale_caps: StaleCaps
    gate_state: str
    gate_approvals: tuple[GateApproval, ...]
    gate_reason: str | None
    penalties: Penalties
    eligibility: EligibilityThresholds
    raw: dict[str, Any]

    @property
    def config_hash(self) -> str:
        """SHA-256 over the canonical JSON of the raw config mapping."""
        return canonical_sha256(self.raw)


def _num(mapping: dict[str, Any], key: str, errors: list[str]) -> float | None:
    value = mapping.get(key)
    if value is None:
        errors.append(f"{key}: required")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{key}: expected a number, got {type(value).__name__}")
        return None
    f = float(value)
    if not math.isfinite(f):
        errors.append(f"{key}: not finite")
        return None
    return f


def _unit(mapping: dict[str, Any], key: str, errors: list[str], *, inclusive: tuple[float, float] = (0.0, 1.0)) -> float | None:
    f = _num(mapping, key, errors)
    if f is not None and not (inclusive[0] <= f <= inclusive[1]):
        errors.append(f"{key}: expected within [{inclusive[0]}, {inclusive[1]}], got {f}")
        return None
    return f


def _section(raw: dict[str, Any], key: str, errors: list[str]) -> dict[str, Any]:
    value = raw.get(key)
    if value is None:
        errors.append(f"{key}: required section")
        return {}
    if not isinstance(value, dict):
        errors.append(f"{key}: expected a mapping")
        return {}
    return value


def load_config(path: str | Path) -> TriageConfig:
    """Load, validate, and hash a triage policy config.

    Raises ConfigValidationError listing every problem at once (R1).
    """
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigValidationError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigValidationError(f"{path}: config must be a YAML mapping")

    errors: list[str] = []

    # --- Required identity fields (Appendix B.6) -------------------------
    policy_version = raw.get("policy_version")
    if not isinstance(policy_version, str) or not policy_version.strip():
        errors.append("policy_version: required non-empty string")
        policy_version = ""
    calibration_owner = raw.get("calibration_owner")
    if not isinstance(calibration_owner, str) or not calibration_owner.strip():
        errors.append("calibration_owner: required non-empty string")
        calibration_owner = ""

    # --- Weights (R1: sum to 1.0 within 1e-9) -----------------------------
    weights_raw = _section(raw, "weights", errors)
    weight_values: dict[str, float] = {}
    for key in WEIGHT_KEYS:
        f = _unit(weights_raw, key, errors)
        if f is not None:
            weight_values[key] = f
    extra = set(weights_raw) - set(WEIGHT_KEYS)
    if extra:
        errors.append(f"weights: unexpected keys {sorted(extra)}")
    if len(weight_values) == len(WEIGHT_KEYS):
        total = sum(weight_values.values())
        if abs(total - 1.0) > WEIGHT_SUM_TOLERANCE:
            errors.append(
                f"weights: must sum to 1.0 within {WEIGHT_SUM_TOLERANCE:g} "
                f"(Appendix B.6), got {total!r}"
            )
        weights = Weights(**weight_values)  # type: ignore[arg-type]
    else:
        weights = Weights(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    # --- Auto-close threshold (R2) ----------------------------------------
    auto_close = _unit(raw, "auto_close_threshold", errors)

    # --- Queue boundaries (R4) --------------------------------------------
    qb_raw = _section(raw, "queue_boundaries", errors)
    p0 = _unit(qb_raw, "p0", errors)
    p1 = _unit(qb_raw, "p1", errors)
    p2 = _unit(qb_raw, "p2", errors)
    if p0 is not None and p1 is not None and p2 is not None and not (p0 > p1 > p2):
        errors.append(f"queue_boundaries: expected p0 > p1 > p2, got {p0}, {p1}, {p2}")
    queue_boundaries = QueueBoundaries(p0 or 0.0, p1 or 0.0, p2 or 0.0)

    # --- Identity tier boundaries (Appendix B.5) ---------------------------
    it_raw = _section(raw, "identity_tier_boundaries", errors)
    confirmed = _unit(it_raw, "confirmed", errors)
    probable = _unit(it_raw, "probable", errors)
    ambiguous = _unit(it_raw, "ambiguous", errors)
    if (
        confirmed is not None
        and probable is not None
        and ambiguous is not None
        and not (confirmed > probable > ambiguous)
    ):
        errors.append(
            f"identity_tier_boundaries: expected confirmed > probable > ambiguous, "
            f"got {confirmed}, {probable}, {ambiguous}"
        )
    tier_boundaries = IdentityTierBoundaries(confirmed or 0.0, probable or 0.0, ambiguous or 0.0)

    # --- Exploration (R7) ---------------------------------------------------
    ex_raw = _section(raw, "exploration", errors)
    review_rate = _unit(ex_raw, "review_rate", errors)
    auto_reject_rate = _unit(ex_raw, "auto_reject_rate", errors)
    seed_raw = ex_raw.get("seed")
    if not isinstance(seed_raw, int) or isinstance(seed_raw, bool):
        errors.append("exploration.seed: required integer")
        seed = 0
    else:
        seed = seed_raw
    exploration = ExplorationConfig(
        review_rate if review_rate is not None else 0.0,
        auto_reject_rate if auto_reject_rate is not None else 0.0,
        seed,
    )

    # --- Stale caps (R6, Appendix B.1: provisional, configurable) ----------
    stale_raw = _section(raw, "stale_caps", errors)
    attempts_raw = stale_raw.get("max_attempts")
    if not isinstance(attempts_raw, int) or isinstance(attempts_raw, bool) or attempts_raw < 1:
        errors.append("stale_caps.max_attempts: required positive integer")
        max_attempts = 1
    else:
        max_attempts = attempts_raw
    max_age = _unit(stale_raw, "max_age_hours", errors, inclusive=(0.0, float("inf")))
    stale_caps = StaleCaps(max_attempts, max_age if max_age is not None else 0.0)

    # --- Penalties (R3: parent section 3.6 does not fix the values) --------
    pen_raw = _section(raw, "penalties", errors)
    pen: dict[str, float] = {}
    for key in (
        "low_real_probability",
        "real_probability_floor",
        "artifact_threshold",
        "incomplete_coverage",
        "coverage_utility_floor",
        "stale_evidence",
        "crowded_field",
        "sso_screen_unavailable",
    ):
        f = _unit(pen_raw, key, errors)
        if f is not None:
            pen[key] = f
    penalties = Penalties(**{k: pen.get(k, 0.0) for k in (
        "low_real_probability", "real_probability_floor", "artifact_threshold",
        "incomplete_coverage", "coverage_utility_floor", "stale_evidence",
        "crowded_field", "sso_screen_unavailable")})  # type: ignore[arg-type]
    if None not in (pen.get("artifact_threshold"), pen.get("real_probability_floor")):
        if pen["artifact_threshold"] > pen["real_probability_floor"]:
            errors.append(
                "penalties: artifact_threshold must be <= real_probability_floor"
            )

    # --- Eligibility thresholds (parent section 3.7 conditions 1-5) --------
    el_raw = _section(raw, "eligibility", errors)
    known_posterior_max = _unit(el_raw, "known_posterior_max", errors)
    real_probability_min = _unit(el_raw, "real_probability_min", errors)
    coverage_utility_min = _unit(el_raw, "coverage_utility_min", errors)
    min_exp_raw = el_raw.get("min_independent_exposures")
    if not isinstance(min_exp_raw, int) or isinstance(min_exp_raw, bool) or min_exp_raw < 1:
        errors.append("eligibility.min_independent_exposures: required positive integer")
        min_exp = 1
    else:
        min_exp = min_exp_raw
    min_snr = _unit(el_raw, "min_snr_per_exposure", errors, inclusive=(0.0, float("inf")))
    min_combined = _unit(el_raw, "min_combined_snr", errors, inclusive=(0.0, float("inf")))
    eligibility = EligibilityThresholds(
        known_posterior_max if known_posterior_max is not None else 0.0,
        real_probability_min if real_probability_min is not None else 0.0,
        coverage_utility_min if coverage_utility_min is not None else 0.0,
        min_exp,
        min_snr if min_snr is not None else 0.0,
        min_combined if min_combined is not None else 0.0,
    )

    # --- Gate (R8, Appendix B.2) -------------------------------------------
    gate_raw = _section(raw, "gate", errors)
    gate_state = gate_raw.get("state")
    if gate_state not in GATE_STATES:
        errors.append(f"gate.state: required explicit value in {GATE_STATES}, got {gate_state!r}")
        gate_state = ""
    approvals_raw = gate_raw.get("approvals") or []
    if not isinstance(approvals_raw, list):
        errors.append("gate.approvals: expected a list")
        approvals_raw = []
    approvals: list[GateApproval] = []
    seen_actors: set[str] = set()
    for i, item in enumerate(approvals_raw):
        if not isinstance(item, dict):
            errors.append(f"gate.approvals[{i}]: expected a mapping")
            continue
        actor = item.get("actor")
        role = item.get("role")
        approved_at = item.get("approved_at")
        if not isinstance(actor, str) or not actor.strip():
            errors.append(f"gate.approvals[{i}].actor: required non-empty string")
            actor = ""
        if role != PI_ADMIN_ROLE:
            errors.append(
                f"gate.approvals[{i}].role: gate-OFF approvals must have role "
                f"{PI_ADMIN_ROLE!r} (Appendix B.2), got {role!r}"
            )
        if not isinstance(approved_at, str) or not approved_at.strip():
            errors.append(f"gate.approvals[{i}].approved_at: required non-empty string")
            approved_at = ""
        if actor and actor in seen_actors:
            errors.append(f"gate.approvals[{i}].actor: {actor!r} is not independent (duplicate)")
        if actor:
            seen_actors.add(actor)
        approvals.append(GateApproval(actor, str(role), str(approved_at)))
    gate_reason = gate_raw.get("reason")
    if gate_state == "OFF":
        pi_admins = [a for a in approvals if a.role == PI_ADMIN_ROLE and a.actor]
        if len(pi_admins) < MIN_PI_ADMIN_APPROVALS:
            errors.append(
                f"gate.state OFF requires >= {MIN_PI_ADMIN_APPROVALS} distinct pi_admin "
                f"approvals (Appendix B.2), got {len(pi_admins)}"
            )
        if not isinstance(gate_reason, str) or not gate_reason.strip():
            errors.append("gate.reason: required written reason when gate.state is OFF")
    elif gate_reason is not None and not isinstance(gate_reason, str):
        errors.append("gate.reason: expected a string or null")

    if errors:
        raise ConfigValidationError(
            f"{path}: invalid triage policy config:\n- " + "\n- ".join(errors)
        )

    return TriageConfig(
        policy_version=policy_version,
        calibration_owner=calibration_owner,
        weights=weights,
        auto_close_threshold=auto_close,  # type: ignore[arg-type]
        queue_boundaries=queue_boundaries,
        identity_tier_boundaries=tier_boundaries,
        exploration=exploration,
        stale_caps=stale_caps,
        gate_state=gate_state,
        gate_approvals=tuple(approvals),
        gate_reason=gate_reason if isinstance(gate_reason, str) else None,
        penalties=penalties,
        eligibility=eligibility,
        raw=raw,
    )
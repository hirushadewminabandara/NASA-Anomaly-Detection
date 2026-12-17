"""Bayesian cross-match engine (parent section 3.7, Phase 1 section 3).

Input: one ``astra.candidate.v1`` record (parent section 4.5) plus six
fixture-backed catalog query results. Output: the parent section 4.5
``crossmatch`` block shape - maximum identity tier, known-object posterior,
coverage utility, terminal-query flag, solar-system screen, and per-catalog
results with manifests and response hashes.

Pipeline (per candidate):
  1. Query every required catalog adapter with its section 3.7 aperture.
  2. For each match: derive the hypothesis when the fixture omits it,
     propagate the catalog position to the candidate epoch (epoch.py),
     combine covariances (candidate + propagated + one systematic floor),
     and evaluate LR = f(r) * (q/n).
  3. Per-catalog many-way posterior over {NO_COUNTERPART} u {match
     hypotheses}; multiple matches sharing a hypothesis collapse to the
     conservative max LR (documented scaffold choice).
  4. Coverage utility over informative states with pre-registered weights;
     terminal-query flag; Phase 1 section 4.2 evidence state.
  5. Global known-object logit: logit(pi_K) + sum_g w_g log(LR_g) with
     dependency groups (dependency_groups.py) and aggregator suppression.
  6. Global tier from the known posterior; per-catalog tiers from per-catalog
     identity posteriors; maximum identity tier = strongest of both.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from crossmatch.adapter_protocol import (
    CandidatePosition,
    CatalogMatch,
    CatalogQueryResult,
    CoverageState,
    Hypothesis,
    Morphology,
    PositionCovariance,
    QueryConstraints,
    TERMINAL_COVERAGE_STATES,
    INFORMATIVE_COVERAGE_STATES,
)
from crossmatch.config import CrossmatchConfig
from crossmatch.dependency_groups import (
    aggregator_suppressed,
    combine_known_logit,
    group_log_likelihood_ratios,
    group_name_for,
)
from crossmatch.epoch import propagate_to_epoch
from crossmatch.likelihood import (
    likelihood_ratio,
    many_way_posterior,
    match_separation_arcsec,
    sigmoid,
)
from crossmatch.tiers import (
    IdentityTier,
    EvidenceState,
    assign_evidence_state,
    assign_identity_tier,
    max_tier,
)

ALGORITHM_VERSION = "crossmatch-engine-0.1.0"

#: Aggregator display names whose matched evidence is suppressed when a
#: required non-aggregator catalog also matched (parent section 3.7).
_AGGREGATOR_KEYS = ("ned", "simbad")

#: Hypothesis derivation when a fixture match omits ``hypothesis``.
def derive_hypothesis(catalog_key: str, morphology: Morphology) -> Hypothesis:
    if catalog_key == "mpc":
        return Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT
    if morphology in (Morphology.GALAXY, Morphology.EXTENDED) and catalog_key in _AGGREGATOR_KEYS:
        return Hypothesis.HOST_OR_RELATED_OBJECT
    return Hypothesis.SAME_ASTROPHYSICAL_OBJECT


@dataclass(frozen=True)
class CandidateRecord:
    """Parsed subset of a parent section 4.5 ``astra.candidate.v1`` record."""

    candidate_id: str
    position: CandidatePosition
    independent_exposures: int
    snr_by_exposure: tuple[float, ...]
    combined_snr: float
    real_probability: float | None
    quality_flags: tuple[str, ...]
    raw: dict[str, Any]

    @property
    def filters(self) -> tuple[str, ...]:
        det = self.raw.get("detection_summary", {})
        return tuple(str(f) for f in (det.get("filters") or ()))


class CandidateLoadError(ValueError):
    """Raised when a candidate record lacks a required parent section 4.5 field."""


_REQUIRED_POSITION_FIELDS = ("ra_icrs_deg", "dec_icrs_deg", "covariance_arcsec2", "epoch_mjd_tdb")
_REQUIRED_DETECTION_FIELDS = ("independent_exposures", "snr_by_exposure", "combined_snr")


def load_candidate(path: str | Path) -> CandidateRecord:
    """Load and validate a candidate record. Raises CandidateLoadError listing
    every missing required field at once (E2: stop on missing fields, never guess)."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CandidateLoadError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise CandidateLoadError(f"{path}: candidate record must be a JSON object")

    missing: list[str] = []
    if raw.get("schema_version") != "astra.candidate.v1":
        missing.append("schema_version (expected 'astra.candidate.v1')")
    if not raw.get("candidate_id"):
        missing.append("candidate_id")
    position = raw.get("position") or {}
    for name in _REQUIRED_POSITION_FIELDS:
        if position.get(name) is None:
            missing.append(f"position.{name}")
    detection = raw.get("detection_summary") or {}
    for name in _REQUIRED_DETECTION_FIELDS:
        if detection.get(name) is None:
            missing.append(f"detection_summary.{name}")
    if missing:
        raise CandidateLoadError(f"{path}: missing required fields: {', '.join(missing)}")

    try:
        covariance = PositionCovariance.from_triplet(position["covariance_arcsec2"])
    except ValueError as exc:
        raise CandidateLoadError(f"{path}: position.covariance_arcsec2 invalid: {exc}") from exc

    scores = raw.get("scores") or {}
    real_probability = scores.get("real_probability")
    if real_probability is not None:
        real_probability = float(real_probability)

    return CandidateRecord(
        candidate_id=str(raw["candidate_id"]),
        position=CandidatePosition(
            ra_deg=float(position["ra_icrs_deg"]),
            dec_deg=float(position["dec_icrs_deg"]),
            covariance=covariance,
            epoch_mjd_tdb=float(position["epoch_mjd_tdb"]),
        ),
        independent_exposures=int(detection["independent_exposures"]),
        snr_by_exposure=tuple(float(s) for s in detection["snr_by_exposure"]),
        combined_snr=float(detection["combined_snr"]),
        real_probability=real_probability,
        quality_flags=tuple(str(f) for f in (detection.get("quality_flags") or ())),
        raw=raw,
    )


@dataclass
class MatchOutcome:
    """Per-match result inside one catalog."""

    match: CatalogMatch
    hypothesis: Hypothesis
    propagated_ra_deg: float
    propagated_dec_deg: float
    propagation_method: str
    separation_arcsec: tuple[float, float]
    likelihood_ratio: float
    posterior: float = 0.0


@dataclass
class CatalogOutcome:
    """Per-catalog result (mirrors a parent section 4.5 ``catalog_results`` entry)."""

    key: str
    display_name: str
    release: str
    coverage_state: CoverageState
    search_radius_arcsec: float
    query_manifest_uri: str
    response_sha256: str
    matches: list[MatchOutcome] = field(default_factory=list)
    identity_posterior: float = 0.0
    identity_tier: IdentityTier = IdentityTier.NO_MATCH
    error: str | None = None
    local_depth_mag: float | None = None

    def to_dict(self) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "catalog": self.display_name,
            "release": self.release,
            "status": self.coverage_state.value,
            "search_radius_arcsec": round(self.search_radius_arcsec, 6),
            "query_manifest_uri": self.query_manifest_uri,
            "response_sha256": self.response_sha256,
            "identity_tier": self.identity_tier.value,
            "posterior": round(self.identity_posterior, 6),
        }
        known = [m for m in self.matches if m.hypothesis in _KNOWN_SET]
        if known:
            dominant = max(known, key=lambda m: m.posterior)
            entry["hypothesis"] = dominant.hypothesis.value
        else:
            entry["hypothesis"] = None
        if self.error:
            entry["error"] = self.error
        if self.local_depth_mag is not None:
            entry["local_depth_mag"] = self.local_depth_mag
        entry["matches"] = [
            {
                "catalog_object_id": m.match.catalog_object_id,
                "ra_deg": m.match.ra_deg,
                "dec_deg": m.match.dec_deg,
                "propagated_ra_deg": round(m.propagated_ra_deg, 9),
                "propagated_dec_deg": round(m.propagated_dec_deg, 9),
                "propagation_method": m.propagation_method,
                "hypothesis": m.hypothesis.value,
                "separation_arcsec": round(math.hypot(*m.separation_arcsec), 6),
                "likelihood_ratio": round(m.likelihood_ratio, 6),
                "posterior": round(m.posterior, 6),
            }
            for m in self.matches
        ]
        return entry


_KNOWN_SET: frozenset[Hypothesis] = frozenset()  # populated lazily from config via set_known_hypotheses


def set_known_hypotheses(known: tuple[str, ...]) -> None:
    """Configure which hypotheses count as 'candidate is a known object'.

    Phase 1 config drives this; module-level because CatalogOutcome.to_dict
    needs it and threading config through every dataclass method is noise.
    """
    global _KNOWN_SET
    _KNOWN_SET = frozenset(Hypothesis(h) for h in known)


@dataclass
class CrossMatchResult:
    """The parent section 4.5 ``crossmatch`` block for one candidate."""

    candidate_id: str
    maximum_identity_tier: IdentityTier
    known_object_probability: float
    coverage_utility: float
    required_queries_terminal: bool
    solar_system_screen: str
    evidence_state: EvidenceState
    catalog_results: list[CatalogOutcome]
    algorithm_version: str = ALGORITHM_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "maximum_identity_tier": self.maximum_identity_tier.value,
            "known_object_probability": round(self.known_object_probability, 6),
            "coverage_utility": round(self.coverage_utility, 6),
            "required_queries_terminal": self.required_queries_terminal,
            "solar_system_screen": self.solar_system_screen,
            "evidence_state": self.evidence_state.value,
            "algorithm_version": self.algorithm_version,
            "catalog_results": [c.to_dict() for c in self.catalog_results],
        }


def _package_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _fixture_uri(config: CrossmatchConfig, catalog_key: str, candidate_id: str) -> str:
    # Machine-independent display (2026-12-17 CI fix): package-relative,
    # else repo-root-relative, else absolute - see crossmatch/fixture_uri.py.
    # Function-local import matches this module's existing lazy-import style
    # (see crossmatch_candidate below) and keeps the import graph simple.
    from crossmatch.fixture_uri import fixture_display_path

    rel = Path(f"{catalog_key}_{candidate_id}.json")
    path = config.resolve(config.fixture_dir / rel.name)
    return f"astra-fixture://{fixture_display_path(path)}"


def crossmatch_candidate(candidate: CandidateRecord, config: CrossmatchConfig) -> CrossMatchResult:
    """Run the full Phase 1 cross-match pipeline for one candidate."""
    from crossmatch.adapters import build_adapters

    set_known_hypotheses(config.known_hypotheses)

    adapters = build_adapters(config)
    unknown = [key for key in config.required_catalogs if key not in adapters]
    if unknown:
        raise ValueError(f"no adapter registered for required catalogs: {unknown}")

    constraints = QueryConstraints(filters=candidate.filters, candidate_id=candidate.candidate_id)
    known_priors_map = {Hypothesis(h): config.hypothesis_priors[h] for h in config.known_hypotheses}
    priors: dict[Hypothesis, float] = {
        Hypothesis.NO_COUNTERPART: config.hypothesis_priors["NO_COUNTERPART"]
    }
    for h, p in config.hypothesis_priors.items():
        if h != "NO_COUNTERPART":
            priors[Hypothesis(h)] = p
    prior_known = sum(known_priors_map.values())

    outcomes: list[CatalogOutcome] = []
    matched_catalogs: set[str] = set()
    catalog_log_lrs: dict[str, float] = {}
    per_catalog_tiers: list[IdentityTier] = []
    coverage_states: list[CoverageState] = []

    sys_var = config.systematic_floor_arcsec ** 2

    for key in config.required_catalogs:
        cat_cfg = config.catalogs[key]
        adapter = adapters[key]
        radius = adapter.search_radius_arcsec(candidate.position, constraints)
        result = adapter.query(candidate.position, radius, candidate.position.epoch_mjd_tdb, constraints)

        outcome = CatalogOutcome(
            key=key,
            display_name=result.display_name or cat_cfg.display_name,
            release=result.release,
            coverage_state=result.coverage_state,
            search_radius_arcsec=radius,
            query_manifest_uri=result.query_manifest_uri or _fixture_uri(config, key, candidate.candidate_id),
            response_sha256=result.response_sha256,
            error=result.error,
            local_depth_mag=result.local_depth_mag,
        )
        coverage_states.append(result.coverage_state)

        if result.coverage_state is CoverageState.MATCHED:
            matched_catalogs.add(key)

        if result.coverage_state is CoverageState.MATCHED and result.matches:
            # Propagate + LR per match.
            for match in result.matches:
                hypothesis = match.hypothesis or derive_hypothesis(key, match.morphology)
                prop = propagate_to_epoch(
                    match, candidate.position, candidate.position.epoch_mjd_tdb, config.epoch
                )
                combined = PositionCovariance(
                    var_ra_arcsec2=candidate.position.covariance.var_ra_arcsec2
                    + prop.covariance.var_ra_arcsec2
                    + sys_var
                    + (sys_var if prop.method == "tangent_plane_degraded" else 0.0),
                    cov_ra_dec_arcsec2=candidate.position.covariance.cov_ra_dec_arcsec2,
                    var_dec_arcsec2=candidate.position.covariance.var_dec_arcsec2
                    + prop.covariance.var_dec_arcsec2
                    + sys_var
                    + (sys_var if prop.method == "tangent_plane_degraded" else 0.0),
                )
                sep = match_separation_arcsec(candidate.position, prop.ra_deg, prop.dec_deg)
                lr = likelihood_ratio(sep, combined, cat_cfg.q_over_n)
                outcome.matches.append(
                    MatchOutcome(
                        match=match,
                        hypothesis=hypothesis,
                        propagated_ra_deg=prop.ra_deg,
                        propagated_dec_deg=prop.dec_deg,
                        propagation_method=prop.method,
                        separation_arcsec=sep,
                        likelihood_ratio=lr,
                    )
                )

            # Many-way posterior: collapse duplicate hypotheses conservatively
            # (max LR per hypothesis), then normalize over ALL hypotheses with
            # evidence in this catalog plus NO_COUNTERPART.
            lr_by_hypothesis: dict[Hypothesis, float] = {}
            for m in outcome.matches:
                if m.hypothesis is Hypothesis.NO_COUNTERPART:
                    continue
                lr_by_hypothesis[m.hypothesis] = max(
                    lr_by_hypothesis.get(m.hypothesis, 0.0), m.likelihood_ratio
                )
            posterior = many_way_posterior(priors, lr_by_hypothesis)
            for m in outcome.matches:
                m.posterior = posterior.get(m.hypothesis, 0.0) if m.hypothesis is not Hypothesis.NO_COUNTERPART else posterior[Hypothesis.NO_COUNTERPART]
            outcome.identity_posterior = sum(
                m.posterior for m in outcome.matches if m.hypothesis in _KNOWN_SET
            )
            outcome.identity_tier = assign_identity_tier(outcome.identity_posterior)
            per_catalog_tiers.append(outcome.identity_tier)

            # Known-type LR contribution for the global logit (aggregator
            # suppression applied later, once all catalogs are seen).
            known_lrs = [m.likelihood_ratio for m in outcome.matches if m.hypothesis in _KNOWN_SET]
            catalog_log_lrs[key] = math.log(max(known_lrs)) if known_lrs else 0.0
        else:
            catalog_log_lrs[key] = 0.0
            per_catalog_tiers.append(IdentityTier.NO_MATCH)

        outcomes.append(outcome)

    # Coverage utility (pre-registered weights; informative states only).
    total_weight = sum(config.catalogs[k].coverage_weight for k in config.required_catalogs)
    informative_weight = sum(
        config.catalogs[k].coverage_weight
        for k, state in zip(config.required_catalogs, coverage_states)
        if state in INFORMATIVE_COVERAGE_STATES
    )
    coverage_utility = (informative_weight / total_weight) if total_weight > 0 else 0.0

    required_terminal = all(
        state in TERMINAL_COVERAGE_STATES for state in coverage_states
    )
    evidence_state = assign_evidence_state(coverage_states, coverage_utility, config.coverage_utility_floor)

    # Aggregator suppression: an aggregator that matched while a required
    # non-aggregator also matched contributes no additional independent LR.
    aggregators = {k for k, c in config.catalogs.items() if c.aggregator}
    suppressed = {
        key
        for key in matched_catalogs
        if aggregator_suppressed(key, matched_catalogs, aggregators)
    }
    for key in suppressed:
        catalog_log_lrs[key] = 0.0

    # Dependency-group combination in logit space.
    group_lrs = group_log_likelihood_ratios(catalog_log_lrs, config.dependency_groups, suppressed)
    group_weights = {name: g.weight for name, g in config.dependency_groups.items()}
    global_logit = combine_known_logit(prior_known, group_lrs, group_weights)
    known_probability = sigmoid(global_logit)

    global_tier = assign_identity_tier(known_probability)
    all_tiers = per_catalog_tiers + [global_tier]
    maximum_tier = max_tier(all_tiers)

    # Solar-system screen from the MPC result (parent section 3.7 condition 5).
    solar_system_screen = _solar_system_screen(outcomes)

    return CrossMatchResult(
        candidate_id=candidate.candidate_id,
        maximum_identity_tier=maximum_tier,
        known_object_probability=known_probability,
        coverage_utility=coverage_utility,
        required_queries_terminal=required_terminal,
        solar_system_screen=solar_system_screen,
        evidence_state=evidence_state,
        catalog_results=outcomes,
    )


def _solar_system_screen(outcomes: list[CatalogOutcome]) -> str:
    """SCREENED_CLEAR / POSSIBLE_MOVING_OBJECT / SCREENING_UNAVAILABLE."""
    mpc = next((o for o in outcomes if o.key == "mpc"), None)
    if mpc is None:
        return "SCREENING_UNAVAILABLE"
    if mpc.coverage_state in (CoverageState.QUERY_FAILED, CoverageState.NOT_QUERIED):
        return "SCREENING_UNAVAILABLE"
    if mpc.coverage_state is CoverageState.STALE_SNAPSHOT:
        return "SCREENING_UNAVAILABLE"
    if any(m.hypothesis is Hypothesis.KNOWN_SOLAR_SYSTEM_OBJECT for m in mpc.matches):
        return "POSSIBLE_MOVING_OBJECT"
    if mpc.coverage_state not in TERMINAL_COVERAGE_STATES:
        return "SCREENING_UNAVAILABLE"
    return "SCREENED_CLEAR"


def evaluate_unidentified_eligibility(
    candidate: CandidateRecord, result: CrossMatchResult, config: CrossmatchConfig
) -> dict[str, Any]:
    """Automated portion of the parent section 3.7 CONFIRMED_UNIDENTIFIED
    eligibility conditions. Condition 6 (human gate on the current evidence
    hash) is never automated and is always reported PENDING.
    """
    set_known_hypotheses(config.known_hypotheses)

    # Condition 1: no known-type match reaches Probable in any required catalog
    # and global P(K|D) < 0.10.
    no_probable = all(
        o.identity_tier is not IdentityTier.PROBABLE and o.identity_tier is not IdentityTier.CONFIRMED
        for o in result.catalog_results
    )
    low_known = result.known_object_probability < 0.10
    cond1 = no_probable and low_known

    # Condition 2: every required catalog and the SSO screen have a terminal,
    # versioned result. QUERY_FAILED / NOT_QUERIED / SCREENING_UNAVAILABLE block.
    cond2 = (
        result.required_queries_terminal
        and all(
            o.coverage_state is not CoverageState.QUERY_FAILED
            and o.coverage_state is not CoverageState.NOT_QUERIED
            for o in result.catalog_results
        )
        and result.solar_system_screen != "SCREENING_UNAVAILABLE"
    )

    # Condition 3: coverage utility >= floor, no MASKED_OR_SHALLOW without
    # uncertainty penalty. Scaffold: any MASKED_OR_SHALLOW blocks (penalty
    # machinery deferred; recorded in TODO.md).
    cond3 = (
        result.coverage_utility >= config.coverage_utility_floor
        and not any(o.coverage_state is CoverageState.MASKED_OR_SHALLOW for o in result.catalog_results)
    )

    # Condition 4: P(real) >= 0.95, no unmitigated artifact flag, >= 2
    # independent exposures each S/N >= 5, combined S/N >= 10.
    # Scaffold: ANY non-empty quality_flags is treated as unmitigated until
    # parent section 4.5 defines the flag vocabulary (TODO.md).
    real_ok = (
        candidate.real_probability is not None
        and candidate.real_probability >= 0.95
        and not candidate.quality_flags
        and candidate.independent_exposures >= 2
        and len(candidate.snr_by_exposure) >= 2
        and all(s >= 5.0 for s in candidate.snr_by_exposure)
        and candidate.combined_snr >= 10.0
    )

    # Condition 5: MPC screen is SCREENED_CLEAR.
    cond5 = result.solar_system_screen == "SCREENED_CLEAR"

    automated = {"cond1_no_known_probable_and_low_global_posterior": cond1, "cond2_terminal_versioned_results": cond2, "cond3_coverage_sufficient": cond3, "cond4_real_and_snr_requirements": real_ok, "cond5_sso_screen_clear": cond5}
    return {
        "candidate_id": candidate.candidate_id,
        "conditions": automated,
        "all_automated_conditions_met": all(automated.values()),
        "human_gate": "PENDING: condition 6 requires a human confirming the current evidence hash; never automated (parent section 3.7).",
        "note": "Automated scaffold evaluation of parent section 3.7 conditions 1-5; condition 6 is out of scope.",
    }
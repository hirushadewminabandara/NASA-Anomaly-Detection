"""Science-review flags (tasks R7, R8; parent section 3.6).

Parent section 3.6: "A separate known_but_anomalous flag may route
unusual known objects to science review without calling them
unidentified." Neither flag has a parent section 4.5 field; both are
explicit typed outputs of this scaffold and fill triage TODO items 2
and 3 (recorded in TODO.md). Thresholds are config-driven; nothing is
hardcoded here (R14).
"""

from __future__ import annotations

from anomaly.models import CrossmatchInput


def known_but_anomalous(
    crossmatch: CrossmatchInput | None,
    anomaly_score: float | None,
    *,
    known_probability_min: float,
    anomaly_min: float,
) -> bool:
    """R7: True only when a crossmatch result is present, its
    known_object_probability is at or above known_probability_min
    (provisional 0.995 per parent section 3.6 AUTO_CLOSED_KNOWN bound)
    AND the ranking-only anomaly_score is at or above anomaly_min
    (provisional 0.5). Any None input yields False (no flag without
    evidence). The flag routes the candidate to science review; it never
    renames the state and never implies identification."""
    if crossmatch is None or anomaly_score is None:
        return False
    return (
        crossmatch.known_object_probability >= known_probability_min
        and anomaly_score >= anomaly_min
    )


def crowded_field_ambiguity(
    local_density: float | None, density_threshold: float
) -> bool | None:
    """R8 tri-state: True when local_density exceeds the config-driven
    threshold, False when it does not, None when the density is
    unavailable. The threshold comparison is strict (>), documented so
    calibration can move it without code changes. Fills triage TODO
    item 3 (parent section 4.5 carries no crowded_field_ambiguity
    field and section 3.6 gives it no numeric definition)."""
    if local_density is None:
        return None
    return local_density > density_threshold
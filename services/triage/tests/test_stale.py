"""AC1 stale-cap tests (task R6, Appendix B.1): 3 attempts / 24 h + versioning."""
from __future__ import annotations

import pytest

from conftest import NOW, load_candidate_fixture
from triage.stale import (
    StaleCaps,
    evaluate_stale,
    parse_timestamp,
    request_reenrichment,
)

CAPS = StaleCaps(max_attempts=3, max_age_hours=24)


def _eval(state, retries, last):
    return evaluate_stale(
        evidence_state=state,
        evidence_retry_count=retries,
        evidence_last_attempt_at=last,
        now=NOW,
        caps=CAPS,
    )


def test_three_attempts_stale():
    ev = _eval("INCOMPLETE_EVIDENCE", 3, "2026-12-14T22:00:00Z")
    assert ev.is_stale
    assert ev.reason == "STALE_ATTEMPTS_REACHED:attempts=3"
    assert ev.attempts_used == 3


def test_twenty_four_hours_stale():
    """Exactly 24 h counts (>= boundary): last attempt 2026-12-14T00:00:00Z."""
    ev = _eval("INCOMPLETE_EVIDENCE", 1, "2026-12-14T00:00:00Z")
    assert ev.is_stale
    assert ev.reason is not None and ev.reason.startswith("STALE_AGE_REACHED")
    assert ev.age_hours == pytest.approx(24.0)


def test_within_caps_not_stale():
    """AC1: 2 attempts / 23 h -> still INCOMPLETE_EVIDENCE."""
    ev = _eval("INCOMPLETE_EVIDENCE", 2, "2026-12-14T01:00:00Z")
    assert not ev.is_stale
    assert ev.reason is None
    assert ev.age_hours == pytest.approx(23.0)


def test_both_caps_reason():
    ev = _eval("QUERY_FAILED", 4, "2026-12-13T00:00:00Z")
    assert ev.is_stale
    assert ev.reason is not None and ev.reason.startswith("STALE_CAPS_REACHED")


def test_evidence_stale_never_refires():
    """B.1: an already-stale candidate is terminal; caps do not re-fire."""
    ev = _eval("EVIDENCE_STALE", 99, "2026-12-01T00:00:00Z")
    assert not ev.is_stale
    assert ev.reason is None


def test_complete_state_caps_do_not_apply():
    """Caps apply to QUERY_FAILED / INCOMPLETE_EVIDENCE only."""
    ev = _eval("COMPLETE", 5, "2026-12-01T00:00:00Z")
    assert not ev.is_stale


def test_none_last_attempt():
    ev = _eval("INCOMPLETE_EVIDENCE", 3, None)
    assert ev.is_stale
    assert ev.age_hours is None
    assert ev.reason == "STALE_ATTEMPTS_REACHED:attempts=3"


def test_reenrichment_mints_new_version():
    """AC1/R5: re-enrichment creates a new assertion version, not a mutation."""
    cand = load_candidate_fixture("candidate_stale_eligible")
    result = request_reenrichment(cand, now=NOW)
    assert result.assertion_version == cand.assertion_version + 1
    assert result.supersedes_candidate_id == cand.candidate_id
    assert result.new_state == "ENRICHING"
    assert result.audit_required is True
    # deterministic successor id (uuid5): same input -> same id
    again = request_reenrichment(cand, now=NOW)
    assert again == result
    # original record untouched (frozen dataclass)
    assert cand.assertion_version == 1
    assert cand.evidence_retry_count == 3


def test_parse_timestamp():
    dt = parse_timestamp("2026-12-15T00:00:00Z")
    assert (dt.year, dt.month, dt.day) == (2026, 12, 15)
    with pytest.raises(ValueError):
        parse_timestamp("not-a-timestamp")
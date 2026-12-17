"""ReportRepository: create / get, the section 2.9 reporting state machine
(invalid edges raise InvalidStateTransition), signoffs, and the
correlation_id / (candidate_id, report_version) unique constraints."""

from __future__ import annotations

import pytest
from conftest import make_candidate, make_report, make_signoff
from persistence.errors import InvalidStateTransition, UniqueViolation


def _candidate(repos, candidate_id="cand-1"):
    repos.candidates.create_candidate(make_candidate(candidate_id))


def test_create_then_get(repos):
    _candidate(repos)
    r = make_report("cand-1")
    repos.reports.create_report(r)
    got = repos.reports.get_report(r.report_id)
    assert got is not None
    assert got.state == "REPORT_DRAFT"
    assert got.package_json == r.package_json


def test_valid_state_machine_path(repos):
    _candidate(repos)
    r = make_report("cand-1")
    repos.reports.create_report(r)
    # REPORT_DRAFT -> APPROVED -> SUBMITTING -> ACKNOWLEDGED
    assert repos.reports.update_report_state(r.report_id, "APPROVED").state == "APPROVED"
    assert repos.reports.update_report_state(r.report_id, "SUBMITTING").state == "SUBMITTING"
    assert repos.reports.update_report_state(r.report_id, "ACKNOWLEDGED").state == "ACKNOWLEDGED"


def test_invalid_state_transition_raises(repos):
    _candidate(repos)
    r = make_report("cand-1")  # REPORT_DRAFT
    repos.reports.create_report(r)
    # REPORT_DRAFT -> ACKNOWLEDGED skips required edges -> invalid (parent 2.9)
    with pytest.raises(InvalidStateTransition):
        repos.reports.update_report_state(r.report_id, "ACKNOWLEDGED")


def test_failed_report_can_return_to_approved(repos):
    _candidate(repos)
    r = make_report("cand-1")
    repos.reports.create_report(r)
    repos.reports.update_report_state(r.report_id, "APPROVED")
    repos.reports.update_report_state(r.report_id, "SUBMITTING")
    repos.reports.update_report_state(r.report_id, "FAILED")
    # FAILED -> APPROVED is a valid recovery edge
    assert repos.reports.update_report_state(r.report_id, "APPROVED").state == "APPROVED"


def test_record_signoff_and_get(repos):
    _candidate(repos)
    r = make_report("cand-1")
    repos.reports.create_report(r)
    s = make_signoff(r.report_id)
    repos.reports.record_signoff(s)
    got = repos.reports.get_signoffs(r.report_id)
    assert len(got) == 1
    assert got[0].signer_subject == s.signer_subject


def test_duplicate_correlation_id_raises(repos):
    _candidate(repos)
    corr = "corr-shared"
    repos.reports.create_report(make_report("cand-1", report_version=1, correlation_id=corr))
    with pytest.raises(UniqueViolation):
        repos.reports.create_report(make_report("cand-1", report_version=2, correlation_id=corr))


def test_duplicate_candidate_version_raises(repos):
    _candidate(repos)
    # Same (candidate_id, report_version), distinct report_id + correlation_id.
    repos.reports.create_report(
        make_report("cand-1", report_version=1, report_id="report-a", correlation_id="corr-a")
    )
    with pytest.raises(UniqueViolation):
        repos.reports.create_report(
            make_report("cand-1", report_version=1, report_id="report-b", correlation_id="corr-b")
        )
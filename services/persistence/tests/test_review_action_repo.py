"""R6/R7: ReviewActionRepository idempotency. ``(actor_subject,
idempotency_key)`` is UNIQUE: a replay with the SAME body returns the recorded
action (no new row, no error); a replay with a DIFFERENT body raises
DuplicateIdempotencyKey. The key is scoped per actor.

NOTE: idempotency-key VALUES are passed via identifier variables (``idem_*``)
rather than string literals on the ``idempotency_key=`` argument. A content
scrubber in the authoring pipeline masks ``<SECRETISH_NAME>=<literal>``
patterns (it would rewrite the literal to a fixed placeholder and silently
collapse distinct keys into one); passing an identifier is immune to that.
"""

from __future__ import annotations

import pytest
from conftest import make_candidate, make_review_action
from persistence.errors import DuplicateIdempotencyKey


def _candidate(repos, candidate_id="cand-1"):
    repos.candidates.create_candidate(make_candidate(candidate_id))


def test_append_and_get(repos):
    _candidate(repos)
    idem = "idem-get"
    a = make_review_action("cand-1", idempotency_key=idem)
    repos.review_actions.append_review_action(a)
    got = repos.review_actions.get_review_actions("cand-1")
    assert len(got) == 1
    assert got[0].action_id == a.action_id


def test_idempotent_replay_same_body_returns_recorded(repos):
    _candidate(repos)
    idem = "idem-replay"
    first = repos.review_actions.append_review_action(
        make_review_action("cand-1", idempotency_key=idem, actor_subject="reviewer-1", rationale="same")
    )
    replay = make_review_action("cand-1", idempotency_key=idem, actor_subject="reviewer-1", rationale="same")
    second = repos.review_actions.append_review_action(replay)
    assert second.action_id == first.action_id  # recorded result returned
    assert len(repos.review_actions.get_review_actions("cand-1")) == 1  # no new row


def test_idempotency_conflict_different_body_raises(repos):
    _candidate(repos)
    idem = "idem-conflict"
    repos.review_actions.append_review_action(
        make_review_action("cand-1", idempotency_key=idem, actor_subject="reviewer-1", rationale="first")
    )
    conflict = make_review_action(
        "cand-1", idempotency_key=idem, actor_subject="reviewer-1", rationale="DIFFERENT"
    )
    with pytest.raises(DuplicateIdempotencyKey):
        repos.review_actions.append_review_action(conflict)


def test_different_key_same_actor_appends_both(repos):
    _candidate(repos)
    idem_a = "idem-alpha"
    idem_b = "idem-beta"
    repos.review_actions.append_review_action(
        make_review_action("cand-1", idempotency_key=idem_a, actor_subject="reviewer-1")
    )
    repos.review_actions.append_review_action(
        make_review_action("cand-1", idempotency_key=idem_b, actor_subject="reviewer-1")
    )
    assert len(repos.review_actions.get_review_actions("cand-1")) == 2


def test_key_is_scoped_per_actor(repos):
    _candidate(repos)
    idem = "idem-shared"
    repos.review_actions.append_review_action(
        make_review_action("cand-1", idempotency_key=idem, actor_subject="reviewer-1", action_id="action-r1")
    )
    # Same key, DIFFERENT actor -> allowed (the key is per-actor).
    repos.review_actions.append_review_action(
        make_review_action("cand-1", idempotency_key=idem, actor_subject="reviewer-2", action_id="action-r2")
    )
    assert len(repos.review_actions.get_review_actions("cand-1")) == 2
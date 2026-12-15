"""AC1 engine integration: all six fixtures + audit event + CLI (R9-R11, AC2/AC3/AC6)."""
from __future__ import annotations

import json

import pytest

from conftest import (
    CANDIDATE_DIR,
    NOW,
    CONFIG_PATH,
    CROSSMATCH_DIR,
    load_candidate_fixture,
    load_crossmatch_fixture,
)
from triage.__main__ import main
from triage.audit import AUDIT_EVENT_FIELDS, hash_audit_event
from triage.config import ConfigValidationError, load_config
from triage.engine import decide, decide_from_paths
from triage.exploration import candidate_exploration_flag

# (fixture stem, expected next state, expected priority, expected queue tier)
FIXTURE_CASES = [
    ("candidate_known_match", "AUTO_CLOSED_KNOWN", 0.571, "P2"),
    ("candidate_p0_anomaly", "PENDING_REVIEW", 0.8975, "P0"),
    ("candidate_p3_low_priority", "PENDING_REVIEW", 0.2425, "P3"),
    ("candidate_artifact", "ARTIFACT_CLOSED", 0.13, "P3"),
    ("candidate_stale_eligible", "EVIDENCE_STALE", 0.0, "P3"),
    ("candidate_incomplete_evidence", "INCOMPLETE_EVIDENCE", 0.34, "P3"),
]
EXPECTED = {name: (state, prio, tier) for name, state, prio, tier in FIXTURE_CASES}


def _state_name(value):
    """Normalize next_state to its string form (enum or str)."""
    return getattr(value, "value", None) or getattr(value, "name", str(value))


@pytest.fixture(
    params=[case[0] for case in FIXTURE_CASES],
    ids=[case[0] for case in FIXTURE_CASES],
)
def fixture_case(request):
    name = request.param
    return name, load_candidate_fixture(name), load_crossmatch_fixture(name)


def test_fixture_decisions(fixture_case, config):
    """AC1/test_engine: each fixture produces the expected decision."""
    name, cand, xm = fixture_case
    d = decide(cand, xm, config, now=NOW)
    state, prio, tier = EXPECTED[name]
    assert _state_name(d.next_state) == state
    assert d.priority == pytest.approx(prio, abs=1e-9)
    assert d.queue_tier == tier
    assert _state_name(d.previous_state) == "ENRICHING"
    assert d.gate_state == "ON"
    assert d.actor is None
    assert d.external_reporting_permitted is False


def test_fixture_exploration_flags(fixture_case, config):
    """AC1: exploration_flag matches the config-seeded hash flag for the
    candidate's routed state (5% review rate / 1% auto-reject rate)."""
    name, cand, xm = fixture_case
    d = decide(cand, xm, config, now=NOW)
    state = _state_name(d.next_state)
    rate = {
        "PENDING_REVIEW": config.exploration.review_rate,
        "AUTO_CLOSED_KNOWN": config.exploration.auto_reject_rate,
    }.get(state, 0.0)
    expected = (
        candidate_exploration_flag(
            candidate_id=cand.candidate_id, seed=config.exploration.seed, rate=rate
        )
        if rate
        else False
    )
    assert d.exploration_flag is expected


def test_gate_off_auto_confirmed(gate_off_config):
    """AC1/R8: gate OFF eligible -> AUTO_CONFIRMED_UNIDENTIFIED with actors
    in the audit event and external reporting structurally disabled."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    d = decide(cand, xm, gate_off_config, now=NOW)
    assert _state_name(d.next_state) == "AUTO_CONFIRMED_UNIDENTIFIED"
    assert d.gate_state == "OFF"
    assert d.actor is not None and len(d.actor) == 2
    assert d.external_reporting_permitted is False
    ev = d.audit_event
    assert ev["gate_state"] == "OFF"
    assert ev["actor"] is not None and len(ev["actor"]) == 2
    assert ev["external_reporting_permitted"] is False


def test_audit_event_complete(config):
    """AC1/R9: the audit event carries every required field + the hash."""
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    d = decide(cand, xm, config, now=NOW)
    ev = d.audit_event
    for field in AUDIT_EVENT_FIELDS:
        assert field in ev, f"audit event missing {field}"
    assert "event_hash" in ev
    record = d.to_dict()
    json.dumps(record)  # the decision record must be JSON-serializable (AC3)
    assert record["audit_event"]["event_hash"] == ev["event_hash"]


def test_audit_hash_reproducible(config):
    """AC1: identical inputs + clock -> byte-identical audit hash (B.3)."""
    cand = load_candidate_fixture("candidate_known_match")
    xm = load_crossmatch_fixture("candidate_known_match")
    d1 = decide(cand, xm, config, now=NOW)
    d2 = decide(cand, xm, config, now=NOW)
    assert d1.audit_event["event_hash"] == d2.audit_event["event_hash"]


def test_audit_hash_detects_tampering(config):
    cand = load_candidate_fixture("candidate_p0_anomaly")
    xm = load_crossmatch_fixture("candidate_p0_anomaly")
    d = decide(cand, xm, config)
    body = {k: v for k, v in d.audit_event.items() if k != "event_hash"}
    assert hash_audit_event(body) == d.audit_event["event_hash"]
    tampered = dict(body)
    tampered["priority"] = 0.99
    assert hash_audit_event(tampered) != d.audit_event["event_hash"]


def test_decide_from_paths_matches_decide(config):
    name = "candidate_known_match"
    cand = load_candidate_fixture(name)
    xm = load_crossmatch_fixture(name)
    direct = decide(cand, xm, config)
    via_paths = decide_from_paths(
        str(CONFIG_PATH),
        str(CANDIDATE_DIR / f"{name}.json"),
        str(CROSSMATCH_DIR / f"{name}.json"),
        now=NOW,
    )
    direct = decide(cand, xm, config, now=NOW)
    assert direct.to_dict() == via_paths.to_dict()


def test_bad_weight_sum_raises(tmp_path, config):
    """AC6: a config whose six weights do not sum to 1.0 (within 1e-9) raises."""
    text = CONFIG_PATH.read_text(encoding="utf-8").replace(
        "anomaly: 0.30", "anomaly: 0.40"
    )
    path = tmp_path / "bad_weights.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigValidationError):
        load_config(str(path))


def test_cli_help(capsys):
    """AC2: python -m triage --help works."""
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0
    assert "--config" in capsys.readouterr().out


def test_cli_known_match(capsys):
    """AC3: CLI runs cleanly on candidate_known_match, emits valid JSON."""
    name = "candidate_known_match"
    rc = main(
        [
            "--config", str(CONFIG_PATH),
            "--candidate", str(CANDIDATE_DIR / f"{name}.json"),
            "--crossmatch", str(CROSSMATCH_DIR / f"{name}.json"),
            "--now", "2026-12-15T00:00:00Z",
        ]
    )
    out = capsys.readouterr().out
    assert rc == 0
    record = json.loads(out)
    assert record["next_state"] == "AUTO_CLOSED_KNOWN"
    assert record["queue_tier"] == "P2"
    assert record["audit_event"]["event_hash"]


def test_cli_bad_weight_sum_exits_2(tmp_path, capsys):
    text = CONFIG_PATH.read_text(encoding="utf-8").replace(
        "anomaly: 0.30", "anomaly: 0.40"
    )
    path = tmp_path / "bad_weights.yaml"
    path.write_text(text, encoding="utf-8")
    rc = main(
        [
            "--config", str(path),
            "--candidate", str(CANDIDATE_DIR / "candidate_known_match.json"),
            "--crossmatch", str(CROSSMATCH_DIR / "candidate_known_match.json"),
        ]
    )
    assert rc == 2
    assert "error" in capsys.readouterr().err


def test_cli_bad_now_exits_2():
    rc = main(
        [
            "--config", str(CONFIG_PATH),
            "--candidate", str(CANDIDATE_DIR / "candidate_known_match.json"),
            "--crossmatch", str(CROSSMATCH_DIR / "candidate_known_match.json"),
            "--now", "not-a-date",
        ]
    )
    assert rc == 2
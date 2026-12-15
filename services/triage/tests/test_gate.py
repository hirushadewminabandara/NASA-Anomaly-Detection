"""AC1 gate tests (task R8, Appendix B.2): config validation + context."""
from __future__ import annotations

import pytest

from conftest import CONFIG_PATH
from triage.config import ConfigValidationError, load_config
from triage.gate import build_gate_context, gate_actor

GATE_ON = 'gate:\n  state: "ON"\n  approvals: []\n  reason: null\n'

TWO_ADMINS = (
    '    - actor: "pi-alpha"\n      role: "pi_admin"\n'
    '      approved_at: "2026-12-14T09:00:00Z"\n'
    '    - actor: "pi-beta"\n      role: "pi_admin"\n'
    '      approved_at: "2026-12-14T09:05:00Z"\n'
)


def _write_config(tmp_path, gate_block):
    """policy_default.yaml with its gate block replaced."""
    text = CONFIG_PATH.read_text(encoding="utf-8")
    head = text[: text.index("\ngate:")]
    path = tmp_path / "policy.yaml"
    path.write_text(head + "\n" + gate_block, encoding="utf-8")
    return str(path)


def test_gate_on_context(config):
    gate = build_gate_context(config)
    assert gate.state == "ON"
    assert gate_actor(gate) is None
    # R8: external reporting is never permitted in Phase 1, gate state included
    assert gate.external_reporting_permitted is False


def test_gate_off_without_approvals_raises(tmp_path):
    path = _write_config(tmp_path, 'gate:\n  state: "OFF"\n  approvals: []\n  reason: "dry run"\n')
    with pytest.raises(ConfigValidationError):
        load_config(path)


def test_gate_off_single_approval_raises(tmp_path):
    one = (
        '    - actor: "pi-alpha"\n      role: "pi_admin"\n'
        '      approved_at: "2026-12-14T09:00:00Z"\n'
    )
    path = _write_config(tmp_path, f'gate:\n  state: "OFF"\n  approvals:\n{one}  reason: "dry run"\n')
    with pytest.raises(ConfigValidationError):
        load_config(path)


def test_gate_off_duplicate_actor_raises(tmp_path):
    """B.2: approvals must be independent actors."""
    dup = (
        '    - actor: "pi-alpha"\n      role: "pi_admin"\n'
        '      approved_at: "2026-12-14T09:00:00Z"\n'
        '    - actor: "pi-alpha"\n      role: "pi_admin"\n'
        '      approved_at: "2026-12-14T09:05:00Z"\n'
    )
    path = _write_config(tmp_path, f'gate:\n  state: "OFF"\n  approvals:\n{dup}  reason: "dry run"\n')
    with pytest.raises(ConfigValidationError):
        load_config(path)


def test_gate_off_missing_reason_raises(tmp_path):
    path = _write_config(tmp_path, f'gate:\n  state: "OFF"\n  approvals:\n{TWO_ADMINS}  reason: null\n')
    with pytest.raises(ConfigValidationError):
        load_config(path)


def test_gate_off_wrong_role_raises(tmp_path):
    wrong = (
        '    - actor: "pi-alpha"\n      role: "reviewer"\n'
        '      approved_at: "2026-12-14T09:00:00Z"\n'
        '    - actor: "pi-beta"\n      role: "pi_admin"\n'
        '      approved_at: "2026-12-14T09:05:00Z"\n'
    )
    path = _write_config(tmp_path, f'gate:\n  state: "OFF"\n  approvals:\n{wrong}  reason: "dry run"\n')
    with pytest.raises(ConfigValidationError):
        load_config(path)


def test_unknown_gate_state_raises(tmp_path):
    path = _write_config(tmp_path, 'gate:\n  state: "MAYBE"\n  approvals: []\n  reason: null\n')
    with pytest.raises(ConfigValidationError):
        load_config(path)


def test_gate_off_valid_context(gate_off_config):
    gate = build_gate_context(gate_off_config)
    assert gate.state == "OFF"
    actor = gate_actor(gate)
    assert actor is not None
    assert len(actor) == 2
    assert gate.external_reporting_permitted is False
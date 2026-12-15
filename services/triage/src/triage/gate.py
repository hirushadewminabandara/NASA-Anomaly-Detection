"""Human gate state and its authorization requirements (task R8, Phase 1
Appendix B.2).

Appendix B.2 rules enforced here and at config load:

- Gate state is explicit (ON | OFF); there is no implicit default.
- Gate OFF requires at least two distinct pi_admin approval records plus a
  written reason; both are recorded in the audit event (actor field).
- Gate OFF never permits external reporting. In Phase 1, external reporting
  is deferred scope entirely, so every decision record carries
  ``external_reporting_permitted: false`` regardless of gate state.
"""

from __future__ import annotations

from dataclasses import dataclass

from triage.config import PI_ADMIN_ROLE, TriageConfig


class GateError(ValueError):
    """Raised when the gate context is internally inconsistent with B.2."""


@dataclass(frozen=True)
class GateContext:
    state: str  # "ON" | "OFF"
    approvals: tuple[tuple[str, str], ...]  # (actor, approved_at) for pi_admin approvers
    reason: str | None
    external_reporting_permitted: bool  # always False in Phase 1


def build_gate_context(config: TriageConfig) -> GateContext:
    """Validate the gate section of a loaded config and build the context.

    Config loading already enforces the B.2 approval requirements for
    gate OFF; this is the defensive re-check the policy layer relies on.
    """
    state = config.gate_state
    if state not in ("ON", "OFF"):
        raise GateError(f"gate state must be ON or OFF, got {state!r}")

    pi_admins = [a for a in config.gate_approvals if a.role == PI_ADMIN_ROLE and a.actor]
    if state == "OFF":
        if len(pi_admins) < 2:
            raise GateError(
                "gate OFF requires >= 2 distinct pi_admin approvals (Appendix B.2), "
                f"got {len(pi_admins)}"
            )
        if not config.gate_reason or not config.gate_reason.strip():
            raise GateError("gate OFF requires a written reason (Appendix B.2)")

    return GateContext(
        state=state,
        approvals=tuple((a.actor, a.approved_at) for a in pi_admins),
        reason=config.gate_reason,
        external_reporting_permitted=False,
    )


def gate_actor(gate: GateContext) -> list[str] | None:
    """Actor list for the audit event: pi_admin approvers when gate OFF,
    None otherwise (the acting principal for a gate-ON decision is the
    pipeline itself; no human approval is recorded)."""
    if gate.state == "OFF":
        return [actor for actor, _ in gate.approvals]
    return None
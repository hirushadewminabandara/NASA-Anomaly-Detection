"""Canonical JSON + SHA-256 audit hashing (PHASE1_SPECIFICATION Appendix B.3).

Canonicalization rules (Appendix B.3, binding for every durable audit event):

- Numbers: 12 significant decimal digits, ROUND_HALF_EVEN; negative zero
  serializes as 0.0; NaN and Infinities are invalid (raise).
- Strings: UTF-8 NFC normalization.
- Objects: keys sorted lexicographically.
- Arrays: order preserved.
- Compact separators (no insignificant whitespace).

The audit event builder assembles the Phase 2 task R9 field set; every
decision produces exactly one event and its SHA-256 over the canonical
serialization, so hashes are reproducible across runs and machines.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from typing import Any

_CANON_SIG_DIGITS = 12


class CanonicalizationError(ValueError):
    """Raised when a payload violates Appendix B.3 (NaN/Inf, non-JSON type)."""


def _format_float(x: float) -> str:
    if x != x or x == float("inf") or x == float("-inf"):
        raise CanonicalizationError(
            "NaN/Infinity floats are invalid in canonical payloads (Appendix B.3)"
        )
    if x == 0.0:
        # Covers -0.0: negative zero canonicalizes to 0.0.
        return "0.0"
    d = Decimal(repr(x))
    with localcontext() as ctx:
        ctx.prec = 60
        _, digits, exp = d.as_tuple()
        nsig = len(digits)
        if nsig > _CANON_SIG_DIGITS:
            place = Decimal(1).scaleb(int(exp) + nsig - _CANON_SIG_DIGITS)
            d = d.quantize(place, rounding=ROUND_HALF_EVEN)
    return format(d, "f")


def canonical_json(value: Any) -> str:
    """Serialize ``value`` to canonical JSON per Appendix B.3.

    Accepts None, bool, int, float, str, list/tuple, and dict with string
    keys. Anything else raises CanonicalizationError.
    """
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _format_float(value)
    if isinstance(value, str):
        return json.dumps(unicodedata.normalize("NFC", value), ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(canonical_json(v) for v in value) + "]"
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, str):
                raise CanonicalizationError(
                    f"canonical JSON object keys must be strings, got {type(k).__name__}"
                )
        items = sorted(value.items(), key=lambda kv: kv[0])
        return (
            "{"
            + ",".join(f"{json.dumps(k, ensure_ascii=False)}:{canonical_json(v)}" for k, v in items)
            + "}"
        )
    raise CanonicalizationError(f"non-JSON type in payload: {type(value).__name__}")


def canonical_sha256(value: Any) -> str:
    """SHA-256 hex digest of the UTF-8 canonical JSON of ``value``."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def hash_audit_event(event: dict[str, Any]) -> str:
    """SHA-256 of one audit event. Raises CanonicalizationError on NaN/Inf."""
    return canonical_sha256(event)


#: The R9 required field set for a triage decision audit event.
AUDIT_EVENT_FIELDS = (
    "candidate_id",
    "assertion_version",
    "evidence_hash",
    "policy_version",
    "config_hash",
    "weights",
    "priority",
    "queue_tier",
    "next_state",
    "transition_reason",
    "exploration_flag",
    "gate_state",
    "actor",
    "timestamp",
    "seed",
    "external_reporting_permitted",
)


def build_audit_event(
    *,
    candidate_id: str,
    assertion_version: int,
    evidence_hash: str,
    policy_version: str,
    config_hash: str,
    weights: dict[str, float],
    priority: float,
    queue_tier: str,
    next_state: str,
    transition_reason: str,
    exploration_flag: bool,
    gate_state: str,
    actor: list[str] | None,
    timestamp: str,
    seed: int,
    external_reporting_permitted: bool = False,
) -> dict[str, Any]:
    """Assemble the audit event dict (R9). The caller is responsible for
    hashing via :func:`hash_audit_event` (which enforces B.3 finiteness)."""
    event: dict[str, Any] = {
        "candidate_id": candidate_id,
        "assertion_version": assertion_version,
        "evidence_hash": evidence_hash,
        "policy_version": policy_version,
        "config_hash": config_hash,
        "weights": dict(weights),
        "priority": priority,
        "queue_tier": queue_tier,
        "next_state": next_state,
        "transition_reason": transition_reason,
        "exploration_flag": exploration_flag,
        "gate_state": gate_state,
        "actor": list(actor) if actor else None,
        "timestamp": timestamp,
        "seed": seed,
        "external_reporting_permitted": external_reporting_permitted,
    }
    missing = [name for name in AUDIT_EVENT_FIELDS if name not in event]
    if missing:  # defensive: builder must never emit a partial event
        raise ValueError(f"audit event missing required fields: {missing}")
    return event
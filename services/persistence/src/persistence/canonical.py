"""Canonical JSON + SHA-256 (PHASE1_SPECIFICATION Appendix B.3).

Reimplemented self-contained (stdlib only) from services/anomaly's
``feature_hash.py`` canonicalizer - the same Appendix B.3 rules - so the
persistence package carries NO cross-service runtime dependency
(PHASE2_PERSISTENCE_SCOPE.md D7).

Appendix B.3 rules (binding for every hash):

- Numbers: 12 significant decimal digits (provisional), rounded
  ROUND_HALF_EVEN; negative zero serializes as ``0.0``; NaN and Infinities
  are invalid inputs (raise :class:`CanonicalizationError`).
- Strings: UTF-8 NFC normalization.
- Objects: keys sorted lexicographically.
- Arrays: order preserved.
- Compact separators (no insignificant whitespace).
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
    keys. Anything else raises :class:`CanonicalizationError`.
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


def event_hash(previous_event_hash: str, payload: dict[str, Any]) -> str:
    """Audit-chain event hash per parent section 4.7.

    ``event_hash = SHA256(previous_event_hash || canonical_event_payload)``,
    where ``canonical_event_payload`` is the UTF-8 canonical JSON of the
    event's content fields. ``previous_event_hash`` is the latest audit row's
    ``event_hash``, or the empty-string sentinel ``""`` for the first row
    (PHASE2_PERSISTENCE_SCOPE.md D7).
    """
    canonical = canonical_json(payload)
    return hashlib.sha256((previous_event_hash + canonical).encode("utf-8")).hexdigest()
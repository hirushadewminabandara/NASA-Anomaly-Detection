"""Canonical feature-vector hashing (PHASE1_SPECIFICATION Appendix B.3).

Canonicalization rules (Appendix B.3, binding for every feature hash):

- Numbers: 12 significant decimal digits ``provisional``, rounded
  ROUND_HALF_EVEN; negative zero serializes as 0.0; NaN and Infinities
  are invalid inputs (raise CanonicalizationError).
- Strings: UTF-8 NFC normalization.
- Objects: keys sorted lexicographically.
- Arrays: order preserved.
- Compact separators (no insignificant whitespace).

The hashed payload carries the detection_id, the feature vector, the
pinned model_versions, the schema version and the numeric rule version
(task R4), so identical inputs reproduce the hash bitwise across runs
and machines (bitwise-identical science values are not claimed; the
hash is reproducible under this declared rule).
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


def compute_feature_hash(
    *,
    detection_id: str,
    features: dict[str, Any],
    model_versions: dict[str, str],
    schema_version: str,
    numeric_rule_version: str,
) -> str:
    """SHA-256 of the canonical feature-hash payload (task R4).

    Raises CanonicalizationError on NaN/Inf anywhere in the feature
    vector (the engine converts this into a CORRUPT_TENSOR abstain).
    """
    payload = {
        "detection_id": detection_id,
        "features": features,
        "model_versions": model_versions,
        "schema_version": schema_version,
        "numeric_rule_version": numeric_rule_version,
    }
    return canonical_sha256(payload)
"""Identity, provenance hashing and canonical JSON (R8, section 4.1/4.3).

Section 4.1: ``detection_id`` is UUIDv5 over
``source_id + source_product_id + native_detection_id +
normalization_version`` for deterministic deduplication. The parent
defines neither the UUIDv5 namespace nor a concatenation separator; the
scaffold pins a declared namespace in config and uses literal
concatenation exactly as written (TODO.md, E2).

``input_sha256`` (section 4.3) is a SHA-256 over a canonical-JSON
provenance payload using the Appendix B.3 rules (12 significant decimal
digits ROUND_HALF_EVEN, NFC strings, sorted keys, array order preserved,
NaN/Inf invalid) - the same discipline services/anomaly/feature_hash.py
implements for the feature hash.

In the scaffold ``source_id`` is the config constant
``"diffextract-scaffold"``: the real source_id comes from the ingest
adapter upstream and the normalization module resolves it (R8, TODO.md).
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
import uuid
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
        return "0.0"  # covers -0.0
    d = Decimal(repr(x))
    with localcontext() as ctx:
        ctx.prec = 60
        _, digits, exp = d.as_tuple()
        if len(digits) > _CANON_SIG_DIGITS:
            place = Decimal(1).scaleb(int(exp) + len(digits) - _CANON_SIG_DIGITS)
            d = d.quantize(place, rounding=ROUND_HALF_EVEN)
    return format(d, "f")


def canonical_json(value: Any) -> str:
    """Serialize to canonical JSON per Appendix B.3."""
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
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def native_detection_id(exposure_id: str, index: int) -> str:
    """Deterministic native id per R8: ``diffextract-<exposure_id>-<index>``.

    The index is assigned by the engine over a deterministic candidate
    ordering (polarity, then y, then x), so the same inputs always
    produce the same native id.
    """
    if not exposure_id:
        raise ValueError("exposure_id must be a non-empty string")
    if index < 0:
        raise ValueError("index must be >= 0")
    return f"diffextract-{exposure_id}-{index:05d}"


def detection_id(
    *,
    namespace_uuid: str,
    source_id: str,
    source_product_id: str,
    native_detection_id: str,
    normalization_version: str,
) -> str:
    """UUIDv5 over the four section 4.1 components, literal concatenation.

    Boundary ambiguity of the literal concatenation (no separator in the
    parent formula) is recorded in TODO.md; the scaffold reproduces the
    formula exactly as written rather than inventing a separator.
    """
    namespace = uuid.UUID(str(namespace_uuid))
    name = source_id + source_product_id + native_detection_id + normalization_version
    return str(uuid.uuid5(namespace, name))


def event_id(
    *,
    namespace_uuid: str,
    source_product_id: str,
    native_detection_id: str,
    detection_id_value: str,
) -> str:
    """Deterministic scaffold event_id.

    Section 4.1 requires an ``event_id`` on every event and section 4.3
    requires one per Detection record, but the real event envelope is
    minted by the ingestion layer (adapter), not by this module. The
    scaffold derives a stable UUIDv5 so records validate and reproduce;
    the gap is recorded in TODO.md.
    """
    namespace = uuid.UUID(str(namespace_uuid))
    name = f"{source_product_id}|{native_detection_id}|{detection_id_value}"
    return str(uuid.uuid5(namespace, name))


def run_id(*, namespace_uuid: str, config_hash: str, science_sha256: str, exposure_ids: tuple[str, ...]) -> str:
    """Deterministic run id: same config + same science pixels + same
    stack membership reproduce the same run (no wall clock, no uuid4)."""
    namespace = uuid.UUID(str(namespace_uuid))
    name = canonical_json(
        {"config_hash": config_hash, "science_sha256": science_sha256, "exposures": list(exposure_ids)}
    )
    return str(uuid.uuid5(namespace, name))


def science_sha256(data) -> str:
    """SHA-256 of the raw science pixel bytes (shape + dtype declared in
    the payload below), for provenance."""
    import numpy as np

    arr = np.asarray(data)
    payload = {
        "shape": list(arr.shape),
        "dtype": str(arr.dtype),
        "sha256": hashlib.sha256(arr.tobytes()).hexdigest(),
    }
    return canonical_sha256(payload)


def input_sha256(
    *,
    config_hash: str,
    science_sha: str,
    reference_sha: str | None,
    exposure_id: str,
) -> str:
    """Section 4.3 ``input_sha256``: canonical hash of the run's inputs."""
    return canonical_sha256(
        {
            "config_hash": config_hash,
            "science_sha256": science_sha,
            "reference_sha256": reference_sha,
            "exposure_id": exposure_id,
        }
    )
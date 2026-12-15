"""Embedding reference and nearest neighbors (task R5).

Given a feature_hash, look up nearest neighbors in the fixture
embedding space (Euclidean distance over the fixture vectors). The
embedding_reference_uri identifies the fixture entry deterministically:
``fixture:<path-as-declared-in-config>#<feature_hash>`` - the path is
the raw YAML value (machine-independent), the hash keys the entry.

Unknown feature_hash -> empty neighbor list and a URI with no entry;
this is NOT an error (the fixture is a scaffold reference space, not a
catalog). An embedding fixture whose vectors contain NaN/Inf is a
documented error at load time.

Parent section 4.5 carries no embedding-reference field; section 3.4
requires "embedding reference" as a module output. The gap is recorded
in TODO.md (E2).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anomaly.models import EmbeddingNeighbor


class EmbeddingFixtureError(ValueError):
    """Raised for an unreadable or structurally invalid embedding fixture."""


@dataclass(frozen=True)
class EmbeddingRefs:
    """The loaded fixture space: feature_hash -> vector."""

    vectors: dict[str, tuple[float, ...]]


def load_embedding_fixture(path: str | Path) -> EmbeddingRefs:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EmbeddingFixtureError(f"{path}: cannot read embedding fixture: {exc}") from exc
    entries = raw.get("embeddings") if isinstance(raw, dict) else None
    if not isinstance(entries, list) or not entries:
        raise EmbeddingFixtureError(f"{path}: fixture must carry a non-empty 'embeddings' array")

    vectors: dict[str, tuple[float, ...]] = {}
    for i, item in enumerate(entries):
        if not isinstance(item, dict):
            raise EmbeddingFixtureError(f"{path}: embeddings[{i}] must be an object")
        fh = item.get("feature_hash")
        vec = item.get("vector")
        if not isinstance(fh, str) or not fh:
            raise EmbeddingFixtureError(f"{path}: embeddings[{i}].feature_hash must be a non-empty string")
        if not isinstance(vec, list) or not vec or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in vec):
            raise EmbeddingFixtureError(f"{path}: embeddings[{i}].vector must be a non-empty array of numbers")
        floats = tuple(float(x) for x in vec)
        if any(not math.isfinite(x) for x in floats):
            raise EmbeddingFixtureError(f"{path}: embeddings[{i}].vector contains NaN/Inf")
        vectors[fh] = floats
    return EmbeddingRefs(vectors=vectors)


def embedding_reference_uri(raw_config_path: str, feature_hash: str) -> str:
    """Deterministic, machine-independent URI for the fixture entry."""
    return f"fixture:{raw_config_path}#{feature_hash}"


def _euclidean(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return math.sqrt(sum((x - y) * (x - y) for x, y in zip(a, b)))


def nearest_neighbors(
    feature_hash: str, refs: EmbeddingRefs, top_k: int
) -> tuple[EmbeddingNeighbor, ...]:
    """Top-k neighbors of feature_hash by Euclidean distance.

    The query entry itself is excluded. References with a vector length
    different from the query's are skipped (distance undefined;
    documented). Unknown feature_hash -> empty tuple (not an error).
    """
    query = refs.vectors.get(feature_hash)
    if query is None:
        return ()
    scored: list[EmbeddingNeighbor] = []
    for other_hash, vec in refs.vectors.items():
        if other_hash == feature_hash or len(vec) != len(query):
            continue
        scored.append(EmbeddingNeighbor(feature_hash=other_hash, distance=_euclidean(query, vec)))
    # Deterministic order: distance asc, then feature_hash asc.
    scored.sort(key=lambda nb: (nb.distance, nb.feature_hash))
    return tuple(scored[:top_k])
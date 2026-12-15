"""Embedding reference lookup and nearest neighbors (task R5, AC1).

The checked-in reference space carries five vectors. The demo detection's
hash (ad0cff4f...) has vector [0.1, -0.2, 0.3, 0.4]; expected neighbor
order at top_k=3 is:
  69471371... distance 0.01          (closest, one axis off by 0.01)
  d8b85cf2... distance sqrt(0.0021)  (~0.0458)
  4ec394a3... distance sqrt(1.3125)  (~1.1456)
eff76c21... has a 5-component vector and is skipped (distance undefined).
"""

from __future__ import annotations

import json
import math

import pytest

from anomaly.embeddings import (
    EmbeddingFixtureError,
    embedding_reference_uri,
    load_embedding_fixture,
    nearest_neighbors,
)

from conftest import DEMO_FEATURE_HASH, EMBEDDINGS  # noqa: F401 (fixture)

REFS = load_embedding_fixture(EMBEDDINGS / "references.json")

NEAREST = "694713712239cd8bcb1a671d0d152deaa63a6241d3a669f1199feca47efe18f8"
MIDDLE = "d8b85cf28e9743fe6abc53d28753a832f037530e484455cdff76f473d69b5433"
FARTHEST = "4ec394a302e98e10459e98850ad05c2385b989ebc52d61e78070c6f709e21f14"
LENGTH_MISMATCH = "eff76c21f5e8f00d1b58f47bd8af02e13d1f7d1c0f18d12349bef5224b1ad6d9"


def test_fixture_loads_five_vectors():
    assert len(REFS.vectors) == 5
    assert DEMO_FEATURE_HASH in REFS.vectors


def test_known_hash_returns_top_k_by_distance():
    neighbors = nearest_neighbors(DEMO_FEATURE_HASH, REFS, 3)
    assert [n.feature_hash for n in neighbors] == [NEAREST, MIDDLE, FARTHEST]
    assert neighbors[0].distance == pytest.approx(0.01)
    assert neighbors[1].distance == pytest.approx(math.sqrt(0.0021))
    assert neighbors[2].distance == pytest.approx(math.sqrt(1.3125))
    # Distances ascend; the length-mismatched reference never appears.
    assert all(a.distance <= b.distance for a, b in zip(neighbors, neighbors[1:]))
    assert all(n.feature_hash != LENGTH_MISMATCH for n in neighbors)
    assert all(n.feature_hash != DEMO_FEATURE_HASH for n in neighbors)


def test_top_k_truncates():
    neighbors = nearest_neighbors(DEMO_FEATURE_HASH, REFS, 1)
    assert [n.feature_hash for n in neighbors] == [NEAREST]


def test_unknown_hash_is_empty_not_an_error():
    assert nearest_neighbors("0" * 64, REFS, 3) == ()


def test_reference_uri_points_at_fixture_and_hash():
    uri = embedding_reference_uri("tests/fixtures/embeddings/references.json", DEMO_FEATURE_HASH)
    assert uri == f"fixture:tests/fixtures/embeddings/references.json#{DEMO_FEATURE_HASH}"


def test_engine_demo_uri_and_neighbors(config):
    from anomaly.engine import AnomalyEngine

    from conftest import load_det

    result = AnomalyEngine(config).score(load_det("det_demo"))
    assert result.embedding_reference_uri == (
        "fixture:tests/fixtures/embeddings/references.json#" + DEMO_FEATURE_HASH
    )
    assert [n.feature_hash for n in result.neighbors] == [NEAREST, MIDDLE, FARTHEST]


def test_engine_unknown_hash_detection_has_empty_neighbors(config, tmp_path):
    # A detection whose hash is not in the reference space: empty
    # neighbor list, valid URI, not an error (documented R5 behavior).
    from dataclasses import replace

    from anomaly.engine import AnomalyEngine

    from conftest import load_det, write_all_model_fixtures

    det = load_det("det_no_prio")
    write_all_model_fixtures(config, det, models_dir=tmp_path)
    result = AnomalyEngine(replace(config, models_dir=tmp_path)).score(det)
    assert result.abstained is False
    assert result.neighbors == ()
    assert result.embedding_reference_uri is not None
    assert result.embedding_reference_uri.endswith("#" + result.feature_hash)


# ---------------------------------------------------------------------------
# invalid fixtures are documented errors at load time
# ---------------------------------------------------------------------------


def test_nan_vector_raises(tmp_path):
    bad = tmp_path / "bad_nan.json"
    bad.write_text(
        json.dumps({"embeddings": [{"feature_hash": "h" * 64, "vector": [float("nan")]}]}),
        encoding="utf-8",
    )
    with pytest.raises(EmbeddingFixtureError):
        load_embedding_fixture(bad)


def test_empty_embeddings_array_raises(tmp_path):
    bad = tmp_path / "bad_empty.json"
    bad.write_text(json.dumps({"embeddings": []}), encoding="utf-8")
    with pytest.raises(EmbeddingFixtureError):
        load_embedding_fixture(bad)


def test_missing_embedding_fixture_raises(tmp_path):
    with pytest.raises(EmbeddingFixtureError):
        load_embedding_fixture(tmp_path / "nope.json")


def test_non_numeric_vector_element_raises(tmp_path):
    bad = tmp_path / "bad_type.json"
    bad.write_text(
        json.dumps({"embeddings": [{"feature_hash": "h" * 64, "vector": ["x"]}]}),
        encoding="utf-8",
    )
    with pytest.raises(EmbeddingFixtureError):
        load_embedding_fixture(bad)
"""Naming tool tests (R4/AC5): ASTRA-YYYY-NNNNNN, deterministic allocation,
collision rejection with matches + posteriors (§9.2)."""

from __future__ import annotations

import json

import pytest

from reporting.naming import (
    NamingCollisionError,
    RegistryStub,
    allocate,
    allocate_and_check,
    check,
    validate_designation,
)


def test_stub_loads(registry_stub):
    assert len(registry_stub.designations) == 4
    desigs = {row["designation"] for row in registry_stub.designations}
    assert desigs == {"ASTRA-2026-000001", "ASTRA-2026-000002",
                      "ASTRA-2026-000004", "ASTRA-2025-000007"}


def _stub(tmp_path, rows) -> RegistryStub:
    p = tmp_path / "stub.json"
    p.write_text(json.dumps({"existing_designations": rows}), encoding="utf-8")
    return RegistryStub.load(p)


def test_stub_rejects_malformed(tmp_path):
    with pytest.raises(ValueError, match="invalid designation format"):
        _stub(tmp_path, [{"designation": "bogus"}])
    with pytest.raises(ValueError, match="missing 'designation'"):
        _stub(tmp_path, [{"source": "TNS"}])
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({"no_key": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="existing_designations"):
        RegistryStub.load(p)


def test_format_validation():
    assert validate_designation("ASTRA-2026-000001") == (2026, 1)
    # width is a minimum, not a cap (§9.2)
    assert validate_designation("ASTRA-2026-0000001") == (2026, 1)
    for bad in ("ASTRA-2026-1", "astra-2026-000001", "ASTRA-26-000001",
                "ASTRA-2026-00000X", "2026-000001", "ASTRA-2026-00001 "):
        with pytest.raises(ValueError, match="invalid designation format"):
            validate_designation(bad)


def test_allocate_max_plus_one(registry_stub):
    # stub has 000001, 000002, 000004 for 2026 -> next is 000005
    assert allocate(registry_stub, 2026) == "ASTRA-2026-000005"


def test_allocate_gap_handling(registry_stub):
    # 000003 is absent from the stub; allocation is max+1, not gap-fill
    assert allocate(registry_stub, 2026) == "ASTRA-2026-000005"


def test_allocate_empty_year():
    empty = RegistryStub(designations=())
    assert allocate(empty, 2030) == "ASTRA-2030-000001"


def test_allocate_other_year(registry_stub):
    assert allocate(registry_stub, 2025) == "ASTRA-2025-000008"


def test_allocate_widens_beyond_min_width():
    # sequence 999999 -> next is 1000000 (7 digits); width is a minimum
    stub = RegistryStub(designations=({"designation": "ASTRA-2026-999999"},))
    assert allocate(stub, 2026) == "ASTRA-2026-1000000"


def test_collision_raises_with_matches(registry_stub):
    with pytest.raises(NamingCollisionError) as ei:
        check(registry_stub, "ASTRA-2026-000002")
    err = ei.value
    assert err.designation == "ASTRA-2026-000002"
    assert len(err.matches) == 1
    # §9.2: collisions return matches and posteriors
    assert err.matches[0]["source"] == "TNS"
    assert err.matches[0]["posterior"] == 0.97


def test_collision_format_checked_first(registry_stub):
    with pytest.raises(ValueError, match="invalid designation format"):
        check(registry_stub, "not-a-designation")


def test_free_designations_no_raise(registry_stub):
    check(registry_stub, "ASTRA-2026-000003")  # gap -> free
    check(registry_stub, "ASTRA-2030-000001")  # other year -> free


def test_allocate_and_check(registry_stub):
    assert allocate_and_check(registry_stub, 2026) == "ASTRA-2026-000005"


def test_allocation_deterministic(registry_stub):
    assert allocate(registry_stub, 2026) == allocate(registry_stub, 2026)


def test_year_validation():
    empty = RegistryStub(designations=())
    for bad in (26, 20260, 999):
        with pytest.raises(ValueError, match="4-digit"):
            allocate(empty, bad)
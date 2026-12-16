"""Compatibility report tests (task R5, AC7): the report exists, lists
every boundary, and every mismatch is resolved-in-bridge or recorded in
TODO.md (mechanically checked: every todo_ref token in the emitted
report must resolve to an anchor in services/integration/TODO.md)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from integration.compatibility import (
    BOUNDARY_ORDER,
    _row,
    build_report,
    render_markdown,
)

TODO_PATH = Path(__file__).resolve().parents[1] / "TODO.md"


def test_report_file_exists(pipeline_result):
    path = pipeline_result.out_paths["compatibility_report"]
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert len(text) > 2000
    assert "boundary compatibility report" in text
    assert "AC7 invariant holds." in text


def test_all_six_boundaries_present(pipeline_result):
    text = pipeline_result.out_paths["compatibility_report"].read_text(encoding="utf-8")
    for boundary in BOUNDARY_ORDER:
        assert f"## {boundary}" in text, f"boundary {boundary!r} missing from the report"


def test_summary_counts_consistent(pipeline_result):
    text = pipeline_result.out_paths["compatibility_report"].read_text(encoding="utf-8")
    match = re.search(
        r"(\d+) mappings across (\d+) boundaries: (\d+) mismatches - (\d+) resolved "
        r"in a bridge, (\d+) recorded in TODO\.md",
        text,
    )
    assert match, "summary line missing/malformed"
    total, boundaries, mismatches, resolved, recorded = (int(g) for g in match.groups())
    assert boundaries == len(BOUNDARY_ORDER)
    assert mismatches == resolved + recorded
    assert total >= mismatches


def test_every_todo_ref_resolves(pipeline_result):
    """AC7 mechanical check: every gap-N / deferred-N token referenced in
    the emitted report exists as an anchor in TODO.md."""
    text = pipeline_result.out_paths["compatibility_report"].read_text(encoding="utf-8")
    todo_text = TODO_PATH.read_text(encoding="utf-8")
    refs = set(re.findall(r"\b(gap-\d+|deferred-\d+)\b", text))
    assert refs, "the report references no TODO anchors at all"
    missing = [
        ref for ref in sorted(refs)
        if not re.search(rf"(\*\*)?{re.escape(ref)}(\*\*)?[:.\s]", todo_text)
        and ref not in todo_text
    ]
    assert not missing, f"TODO anchors referenced but missing from TODO.md: {missing}"


def test_empty_run_report():
    report = build_report(
        scenario="no_match_everywhere",
        config_hashes={"diffextract": "0" * 64},
        empty_run=True,
    )
    assert report.empty_run is True
    assert all_mismatches_ok(report)
    assert report.boundary_summaries["adapter->diffextract"]["mismatches"] >= 1
    markdown = render_markdown(report)
    assert "zero-detection run" in markdown
    assert "AC7 invariant holds." in markdown


def test_missing_boundary_raises():
    """build_report fails loudly if a boundary row set is incomplete."""
    import integration.compatibility as compat

    original = compat._adapter_boundary_rows
    compat._adapter_boundary_rows = lambda: []
    try:
        with pytest.raises(ValueError, match="missing boundaries"):
            build_report(
                scenario="no_match_everywhere",
                config_hashes={},
                record=object(),  # non-empty path triggers the full row set
            )
    finally:
        compat._adapter_boundary_rows = original


def test_row_validation():
    ok = _row("b", "s", "t", "direct", "direct", "note")
    assert ok.kind == "direct"
    with pytest.raises(ValueError):
        _row("b", "s", "t", "bogus-kind", "direct", "note")
    with pytest.raises(ValueError):
        _row("b", "s", "t", "direct", "resolved-in-bridge", "note")
    with pytest.raises(ValueError):
        _row("b", "s", "t", "mapped", "direct", "note")
    with pytest.raises(ValueError):
        _row("b", "s", "t", "gap", "recorded-in-todo", "note", todo_ref=None)


def all_mismatches_ok(report) -> bool:
    return report.all_mismatches_resolved_or_recorded

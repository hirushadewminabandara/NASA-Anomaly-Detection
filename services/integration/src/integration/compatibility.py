"""Boundary-by-boundary compatibility report (task R2 step 10, AC7).

Every boundary the harness crosses is listed with its field mappings.
Each mapping row carries a ``kind`` and a ``resolution``:

kind:
- ``direct``      - the field passes through unchanged (same name, same
                    value semantics) at this boundary.
- ``mapped``      - the bridge renames/reorganizes the field to satisfy
                    the downstream contract (documented transformation).
- ``synthesized`` - the downstream contract requires a value the upstream
                    modules do not produce in Phase 1; the bridge derives
                    it deterministically from documented inputs.
- ``dropped``     - the field is not consumed at this boundary but
                    travels in the bundle / the section 4.5 record (no
                    loss; documented pass-through).
- ``gap``         - a real mismatch with no clean Phase 1 resolution
                    (missing parent-schema home, deferred product,
                    placeholder); it MUST be categorized in TODO.md.

resolution:
- ``direct``             - kind == direct, nothing to resolve.
- ``resolved-in-bridge`` - the mismatch is resolved by a documented
                           bridge transformation/synthesis/pass-through.
- ``recorded-in-todo``   - the mismatch is categorized in TODO.md under
                           the ``todo_ref`` anchor (gap-N / deferred-N).

AC7 invariant (asserted mechanically by tests/test_compatibility.py):
every row with kind != "direct" has resolution in
{"resolved-in-bridge", "recorded-in-todo"}, and every
"recorded-in-todo" row's todo_ref resolves to an entry that actually
exists in services/integration/TODO.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: The six boundaries the harness crosses (task AC7), in chain order.
BOUNDARY_ORDER = (
    "adapter->diffextract",
    "diffextract->anomaly",
    "anomaly->triage",
    "crossmatch->triage",
    "crossmatch->candidate",
    "all->candidate->web",
)

KINDS = ("direct", "mapped", "synthesized", "dropped", "gap")
RESOLUTIONS = ("direct", "resolved-in-bridge", "recorded-in-todo")


@dataclass(frozen=True)
class MappingRow:
    """One field-level mapping (or mismatch) at one boundary."""

    boundary: str
    source: str
    target: str
    kind: str
    resolution: str
    todo_ref: str | None
    note: str


@dataclass(frozen=True)
class CompatibilityReport:
    """The full boundary report for one pipeline run."""

    scenario: str
    rows: tuple[MappingRow, ...]
    empty_run: bool
    note: str | None = None
    values: dict[str, Any] | None = None

    @property
    def boundary_summaries(self) -> dict[str, dict[str, int]]:
        """Per-boundary counts: total mappings, mismatches (kind !=
        direct), resolved-in-bridge, recorded-in-todo."""
        out: dict[str, dict[str, int]] = {}
        for boundary in BOUNDARY_ORDER:
            rows = [r for r in self.rows if r.boundary == boundary]
            mismatches = [r for r in rows if r.kind != "direct"]
            out[boundary] = {
                "mappings": len(rows),
                "mismatches": len(mismatches),
                "resolved_in_bridge": sum(
                    1 for r in mismatches if r.resolution == "resolved-in-bridge"
                ),
                "recorded_in_todo": sum(
                    1 for r in mismatches if r.resolution == "recorded-in-todo"
                ),
            }
        return out

    @property
    def all_mismatches_resolved_or_recorded(self) -> bool:
        """AC7 invariant: every non-direct row is resolved or recorded."""
        return all(
            r.kind == "direct"
            or r.resolution in ("resolved-in-bridge", "recorded-in-todo")
            for r in self.rows
        )

    @property
    def todo_refs(self) -> tuple[str, ...]:
        """Every TODO anchor the report references (for the mechanical
        test_compatibility check against TODO.md)."""
        return tuple(
            dict.fromkeys(r.todo_ref for r in self.rows if r.todo_ref)
        )


def _row(
    boundary: str,
    source: str,
    target: str,
    kind: str,
    resolution: str,
    note: str,
    todo_ref: str | None = None,
) -> MappingRow:
    if kind not in KINDS:
        raise ValueError(f"unknown mapping kind {kind!r}")
    if resolution not in RESOLUTIONS:
        raise ValueError(f"unknown resolution {resolution!r}")
    if kind == "direct" and resolution != "direct":
        raise ValueError("a direct row must carry the direct resolution")
    if kind != "direct" and resolution == "direct":
        raise ValueError(f"a {kind} row cannot carry the direct resolution")
    if resolution == "recorded-in-todo" and not todo_ref:
        raise ValueError("a recorded-in-todo row must carry a todo_ref")
    return MappingRow(boundary, source, target, kind, resolution, todo_ref, note)


def _adapter_boundary_rows() -> list[MappingRow]:
    return [
        _row(
            "adapter->diffextract",
            "rapid_replay_adapter replay packets (.json/.jsonl normalized "
            "alerts; astra.alert.normalized.v1)",
            "diffextract ExposureInput (FITS science exposure + reference "
            "stack)",
            "gap",
            "recorded-in-todo",
            "The adapter fixtures carry normalized alert JSON, not FITS "
            "cutouts (0 .fits files in the ingest tree - verified 2026-12-16); "
            "the chain starts at diffextract. Task SCOPE: do NOT fabricate "
            "FITS exposures just to fake the boundary.",
            todo_ref="gap-12",
        ),
    ]


def _diff_to_anomaly_rows(values: dict[str, Any]) -> list[MappingRow]:
    return [
        _row(
            "diffextract->anomaly",
            "DetectionRecord.detection_id",
            "DetectionInput.detection_id",
            "direct",
            "direct",
            "Verbatim (the bridge keys the seeded light curve on it).",
        ),
        _row(
            "diffextract->anomaly",
            "DetectionRecord.photometry.{flux_njy, flux_error_njy, snr, "
            "mag_ab, mag_error_ab, limiting_flux_njy_5sigma, "
            "is_upper_limit, measurement_status}",
            "features.photometry.*",
            "mapped",
            "resolved-in-bridge",
            "Values verbatim; regrouped into the anomaly feature-group "
            "contract (required_feature_groups includes 'photometry').",
        ),
        _row(
            "diffextract->anomaly",
            "DetectionRecord.photometry.snr",
            "features.combined_snr (bounded leaf, [0, 1000])",
            "mapped",
            "resolved-in-bridge",
            "The anomaly config declares combined_snr as a bounded feature; "
            "the detection SNR is the only combined-SNR source in a "
            "single-exposure chain.",
        ),
        _row(
            "diffextract->anomaly",
            "DetectionRecord.shape.{a_arcsec, b_arcsec, theta_deg, "
            "kron_radius_arcsec, r90_arcsec}",
            "features.cutout.{shape_a_arcsec, shape_b_arcsec, "
            "shape_theta_deg, kron_radius_arcsec, r90_arcsec, descriptor, "
            "polarity, measurement_status}",
            "mapped",
            "resolved-in-bridge",
            "Cutout DESCRIPTORS only - never pixels (anomaly SCOPE). "
            "polarity <- sign(photometry.flux_njy).",
        ),
        _row(
            "diffextract->anomaly",
            "DetectionRecord.quality_flags",
            "features.quality_flags",
            "direct",
            "direct",
            "Verbatim list (task R2 step 2 source field).",
        ),
        _row(
            "diffextract->anomaly",
            "(no upstream source)",
            "features.lightcurve.{n_points, time_span_mjd, flux_median_njy, "
            "flux_amplitude_njy, flux_err_median_njy}",
            "synthesized",
            "resolved-in-bridge",
            "Seeded synthetic light curve: +-5% flux scaling + seeded "
            "gaussian noise on the committed baseline template, keyed by "
            "detection_id (deterministic). No real light-curve product "
            "exists in Phase 1.",
            todo_ref="deferred-2",
        ),
        _row(
            "diffextract->anomaly",
            "(no upstream source)",
            "features.{sharpness, fwhm_arcsec, amplitude} (bounded leaves)",
            "synthesized",
            "resolved-in-bridge",
            "Documented approximations: sharpness = min(a,b)/max(a,b); "
            "fwhm_arcsec = 2 * a_arcsec; amplitude = log10(1 + flux_njy) "
            "(the configured bound is [0, 10] while raw fluxes run to ~1e5 "
            "nJy). Not engineered features.",
            todo_ref="deferred-1",
        ),
        _row(
            "diffextract->anomaly",
            "DetectionRecord.detection_id + features + pinned model_versions "
            "+ schema_version + numeric_rule_version",
            "feature_hash",
            "mapped",
            "resolved-in-bridge",
            "Computed via anomaly's OWN compute_feature_hash (called, never "
            "re-implemented) with exactly the inputs the engine re-derives "
            "internally, so the hash matches the engine's and keys the "
            "injected model fixtures.",
        ),
        _row(
            "diffextract->anomaly",
            "DetectionRecord.{event_id, object_id, source_product_id, "
            "native_detection_id, ra_icrs_deg, dec_icrs_deg, epoch_mjd_tdb, "
            "position_covariance, healpix_nside64, features_uri, "
            "run_manifest_uri, input_sha256, extension}",
            "(not consumed by DetectionInput)",
            "dropped",
            "resolved-in-bridge",
            "No DetectionInput home; travels in the bundle and the section "
            "4.5 record (no loss).",
        ),
    ]


def _anomaly_to_triage_rows(values: dict[str, Any]) -> list[MappingRow]:
    return [
        _row(
            "anomaly->triage",
            "ScoreResult.priority_inputs.to_dict()",
            "triage CandidateRecord.priority_inputs.{class_utility, rarity, "
            "urgency, feasibility, evidence_quality}",
            "direct",
            "direct",
            "to_dict() emits exactly the triage PriorityInputs field names "
            "(verbatim block; the C/R/U/F/E producer is unresolved upstream "
            "- triage TODO item 1 - so the values come from the anomaly "
            "config defaults with priority_input_source 'config').",
        ),
        _row(
            "anomaly->triage",
            "ScoreResult.known_but_anomalous",
            "triage CandidateRecord.known_but_anomalous",
            "direct",
            "direct",
            "Verbatim. Single-pass chain (anomaly runs before crossmatch) "
            "keeps it False; the two-pass refinement is deferred.",
            todo_ref="deferred-6",
        ),
        _row(
            "anomaly->triage",
            "ScoreResult.crowded_field_ambiguity",
            "triage CandidateRecord.crowded_field_ambiguity",
            "direct",
            "direct",
            "Verbatim tri-state (bool | None); the triage loader applies its "
            "own bool() default.",
        ),
        _row(
            "anomaly->triage",
            "ScoreResult.{real_probability, anomaly_score}",
            "triage CandidateRecord.scores.{real_probability, anomaly_score}",
            "direct",
            "direct",
            "Verbatim (the pipeline asserts a scored, non-abstained run "
            "before bridging).",
        ),
        _row(
            "anomaly->triage",
            "ScoreResult.{ood_score, uncertainty, conformal_set, neighbors, "
            "embedding_reference_uri, feature_hash, priority_input_source, "
            "model_versions}",
            "(no triage input; partial section 4.5 home)",
            "gap",
            "recorded-in-todo",
            "The binary conformal set (REAL/ARTIFACT) has no section 4.5 "
            "home (web TODO item 9); carried in extension.anomaly_conformal_set "
            "and the bundle. The remaining fields travel in the bundle.",
            todo_ref="gap-4",
        ),
    ]


def _crossmatch_to_triage_rows() -> list[MappingRow]:
    return [
        _row(
            "crossmatch->triage",
            "CrossMatchResult.to_dict() (ALL fields, verbatim)",
            "triage load_crossmatch input",
            "direct",
            "direct",
            "As-is with zero transformation - the triage models docstring "
            "states triage performs no transformation on any crossmatch "
            "field. Consumed through triage's OWN loader.",
        ),
    ]


def _crossmatch_to_candidate_rows(values: dict[str, Any]) -> list[MappingRow]:
    return [
        _row(
            "crossmatch->candidate",
            "CrossMatchResult.to_dict() minus {candidate_id, "
            "algorithm_version}",
            "section 4.5 crossmatch block.{maximum_identity_tier, "
            "known_object_probability, coverage_utility, "
            "required_queries_terminal, solar_system_screen, "
            "evidence_state, catalog_results}",
            "mapped",
            "resolved-in-bridge",
            "candidate_id is redundant at record top level; "
            "algorithm_version moves to extension.crossmatch_algorithm_version.",
        ),
        _row(
            "crossmatch->candidate",
            "CrossMatchResult.evidence_state (inside the block)",
            "section 4.5 crossmatch block.evidence_state",
            "gap",
            "recorded-in-todo",
            "Section 4.5 does not define evidence_state inside the crossmatch "
            "block (web TODO item 4); kept in the block + duplicated at top "
            "level as the Phase 1 section 4.2 evidence-state field.",
            todo_ref="gap-3",
        ),
        _row(
            "crossmatch->candidate",
            "CrossMatchResult.catalog_results",
            "section 4.5 crossmatch.catalog_results",
            "direct",
            "direct",
            "Verbatim per-catalog outcomes (the scenario's six "
            "NO_MATCH_WITHIN_COVERAGE answers).",
        ),
        _row(
            "crossmatch->candidate",
            "catalog_results[].hypothesis (null on NO_MATCH rows; "
            "identity_tier/posterior null-safety too)",
            "web zod catalog_result .optional() fields (string | undefined "
            "- explicit null rejected)",
            "mapped",
            "resolved-in-bridge",
            "crossmatch emits hypothesis: null when no match supports a "
            "hypothesis; the web zod .optional() rejects explicit null. The "
            "bridge drops null-valued optional keys (semantics-preserving: "
            "absent == no hypothesis). The web MOCKS' null hypothesis never "
            "hit candidateSchema (catalog matches load outside record "
            "validation). Real parent-schema mismatch, documented as gap-13.",
            todo_ref="gap-13",
        ),
    ]


def _all_to_candidate_web_rows(values: dict[str, Any]) -> list[MappingRow]:
    survey = values.get("survey", "?")
    return [
        _row(
            "all->candidate->web",
            "assembled section 4.5 record (+ Phase 1 section 4.2 evidence "
            "fields + extension block)",
            "web BFF zod candidateSchema (REAL services/web/bff/src/"
            "schemas/candidate.ts via tsx)",
            "direct",
            "direct",
            "AC3: the Node/tsx script exits 0 (required). The script imports "
            "the actual schema file - never a copy, never a "
            "re-implementation (task R9).",
        ),
        _row(
            "all->candidate->web",
            "extension.{feature_hash, known_but_anomalous, "
            "crowded_field_ambiguity, anomaly_conformal_set, "
            "priority_input_source, model_versions, "
            "crossmatch_algorithm_version, exploration_flag, "
            "triage_transition_reason, module_config_hashes}",
            "zod extension schema (contract: {queue_tier, priority_inputs, "
            "config_hash})",
            "gap",
            "recorded-in-todo",
            "The web zod extension schema carries the 3-key contract; zod "
            "strips unknown keys on parse (the record passes validation). "
            "The extras use the exact module field names (task R2 step 8); "
            "a schema extension is deferred.",
            todo_ref="gap-11",
        ),
        _row(
            "all->candidate->web",
            "evidence payload (detection + feature_hash + crossmatch + "
            "scores)",
            "evidence.evidence_hash",
            "mapped",
            "resolved-in-bridge",
            "Canonical SHA-256 via anomaly's own canonical_sha256 "
            "(Appendix B.3 discipline - never a second implementation). "
            "Deterministic for identical inputs.",
        ),
        _row(
            "all->candidate->web",
            "detection_id (sha256-derived 6 digits)",
            "internal_designation ('ASTRA-2026-XXXXXX')",
            "synthesized",
            "recorded-in-todo",
            "Provisional deterministic derivation; the designation tool is "
            "out of Phase 1 scope.",
            todo_ref="gap-9",
        ),
        _row(
            "all->candidate->web",
            "(no upstream classifier product)",
            "provisional_classification.{label UNKNOWN, conformal_set "
            "[UNKNOWN], confidence 0.0, abstained true, model_uri deferred}",
            "synthesized",
            "recorded-in-todo",
            "The provisional classifier is NOT implemented in Phase 1 "
            "(PHASE1_SPECIFICATION Appendix A); honest UNKNOWN/abstained "
            "placeholder, never a fabricated score.",
            todo_ref="gap-8",
        ),
        _row(
            "all->candidate->web",
            "(no upstream cutout product)",
            "evidence.cutout_manifest_uri (memory:// placeholder)",
            "gap",
            "recorded-in-todo",
            "No cutout product exists in Phase 1; the URI is a documented "
            "placeholder (feature_uri / replay_manifest_uri are the real "
            "diffextract URIs).",
            todo_ref="gap-7",
        ),
        _row(
            "all->candidate->web",
            "(no deployment pipeline)",
            "provenance.{code_commit '0'*40, container_digest 'sha256:'"
            "+ '0'*64}",
            "gap",
            "recorded-in-todo",
            "Zero placeholders until a deployment pipeline stamps real "
            "values; run_id / model_versions / policy_version are real.",
            todo_ref="gap-6",
        ),
        _row(
            "all->candidate->web",
            "anomaly model_versions {real_bogus, anomaly, ood}",
            "provenance.model_versions {real_bogus, anomaly, classifier} "
            "+ extension.model_versions (full set)",
            "mapped",
            "recorded-in-todo",
            "Section 4.5 expects {real_bogus, anomaly, classifier}; anomaly "
            "emits {real_bogus, anomaly, ood}. classifier <- "
            "'provisional-classifier-deferred'; the full emitted set is "
            "kept in extension.model_versions (exact module names).",
            todo_ref="gap-5",
        ),
        _row(
            "all->candidate->web",
            "DetectionRecord.extension.survey (real module value)",
            "detection_summary.survey",
            "mapped",
            "recorded-in-todo",
            f"Real value {survey!r} wins in the integration record; the web "
            "MOCKS used the literal 'ROMAN_SIMULATED' (value-level "
            "divergence, not a field-name mismatch).",
            todo_ref="gap-10",
        ),
        _row(
            "all->candidate->web",
            "single science exposure",
            "detection_summary.{independent_exposures 1, snr_by_exposure "
            "[snr], combined_snr snr}",
            "synthesized",
            "recorded-in-todo",
            "One detection -> one exposure in this chain; multi-exposure "
            "aggregation happens at event level in a later phase.",
            todo_ref="deferred-5",
        ),
        _row(
            "all->candidate->web",
            "detection_id",
            "candidate_id (UUIDv5, pinned namespace + prefix)",
            "mapped",
            "recorded-in-todo",
            "Parent 5.3 wants uuid candidate ids; the derivation is pinned "
            "in to_crossmatch and lets the committed catalog fixtures match "
            "the runtime id. Resolves the web mock string-id tension for "
            "real records.",
            todo_ref="gap-2",
        ),
        _row(
            "all->candidate->web",
            "wiring config (this harness)",
            "extension.config_hash (+ extension.module_config_hashes for "
            "all four modules)",
            "mapped",
            "resolved-in-bridge",
            "Section 4.5 has no config_hash field (web TODO item 3); the "
            "zod extension contract carries one hash - the wiring config "
            "hash - and all four module config hashes travel in "
            "extension.module_config_hashes.",
        ),
        _row(
            "all->candidate->web",
            "TriageDecision.{priority, next_state, queue_tier, "
            "exploration_flag, transition_reason}",
            "scores.priority, status, extension.{queue_tier, "
            "exploration_flag, triage_transition_reason}",
            "mapped",
            "resolved-in-bridge",
            "priority/next_state have section 4.5 homes; queue_tier / "
            "exploration_flag / transition_reason do not (web TODO items "
            "1-2) and travel in the extension block with the exact module "
            "field names.",
            todo_ref="gap-1",
        ),
        _row(
            "all->candidate->web",
            "TriageDecision.audit_event.event_hash",
            "review.audit_cursor ('audit:' + first 16 hex chars)",
            "mapped",
            "resolved-in-bridge",
            "Section 4.5 cursor format vs. the triage audit event hash: "
            "documented adaptation. The FULL audit event (16 fields + "
            "event_hash) travels in the bundle.",
        ),
    ]


def build_report(
    *,
    scenario: str,
    config_hashes: dict[str, str],
    empty_run: bool = False,
    record: Any = None,
    score: Any = None,
    xmatch: Any = None,
    decision: Any = None,
    candidate_record: dict[str, Any] | None = None,
) -> CompatibilityReport:
    """Build the compatibility report for one pipeline run. ``record`` /
    ``score`` / ``xmatch`` / ``decision`` / ``candidate_record`` are the
    module outputs (used for dynamic values); omit them (or pass
    ``empty_run=True``) for the zero-detection clean path."""
    if empty_run or record is None:
        rows = list(_adapter_boundary_rows())
        return CompatibilityReport(
            scenario=scenario,
            rows=tuple(rows),
            empty_run=True,
            note=(
                "zero-detection run: only the adapter boundary applies; the "
                "downstream boundaries were not crossed"
            ),
            values={"config_hashes": dict(config_hashes)},
        )

    values: dict[str, Any] = {
        "config_hashes": dict(config_hashes),
        "survey": str((getattr(record, "extension", None) or {}).get("survey", "?")),
        "detection_id": getattr(record, "detection_id", "?"),
        "feature_hash": getattr(score, "feature_hash", "?"),
        "evidence_hash": (candidate_record or {}).get("evidence", {}).get("evidence_hash", "?"),
        "candidate_id": (candidate_record or {}).get("candidate_id", "?"),
        "model_versions": getattr(getattr(score, "model_versions", None), "to_dict", lambda: {})(),
    }

    rows: list[MappingRow] = []
    rows.extend(_adapter_boundary_rows())
    rows.extend(_diff_to_anomaly_rows(values))
    rows.extend(_anomaly_to_triage_rows(values))
    rows.extend(_crossmatch_to_triage_rows())
    rows.extend(_crossmatch_to_candidate_rows(values))
    rows.extend(_all_to_candidate_web_rows(values))

    # Structural invariants (fail loudly rather than emit a broken report).
    for row in rows:
        if row.boundary not in BOUNDARY_ORDER:
            raise ValueError(f"row outside the known boundaries: {row.boundary}")
    if not all(
        any(r.boundary == b for r in rows) for b in BOUNDARY_ORDER
    ):
        missing = [b for b in BOUNDARY_ORDER if not any(r.boundary == b for r in rows)]
        raise ValueError(f"report is missing boundaries: {missing}")

    return CompatibilityReport(
        scenario=scenario,
        rows=tuple(rows),
        empty_run=False,
        values=values,
    )


def render_markdown(report: CompatibilityReport) -> str:
    """Render the report as markdown (the emitted compatibility artifact)."""
    lines: list[str] = []
    lines.append("# ASTRA Phase 1 integration - boundary compatibility report")
    lines.append("")
    lines.append(f"Scenario: `{report.scenario}`" + (" (zero-detection run)" if report.empty_run else ""))
    values = report.values or {}
    if values.get("config_hashes"):
        lines.append("")
        lines.append("Config hashes (canonical SHA-256 of each wiring config):")
        for name, digest in values["config_hashes"].items():
            lines.append(f"- `{name}`: `{digest}`")
    for key in ("detection_id", "candidate_id", "feature_hash", "evidence_hash"):
        if values.get(key) not in (None, "?"):
            lines.append(f"- {key}: `{values[key]}`")
    if report.note:
        lines.append("")
        lines.append(f"> {report.note}")
    lines.append("")
    lines.append(
        "Every row with kind != `direct` is a mismatch; AC7 requires each to "
        "be `resolved-in-bridge` or `recorded-in-todo` (the todo_ref anchor "
        "resolves to an entry in `services/integration/TODO.md`)."
    )
    lines.append("")

    summaries = report.boundary_summaries
    for boundary in BOUNDARY_ORDER:
        rows = [r for r in report.rows if r.boundary == boundary]
        s = summaries[boundary]
        lines.append(f"## {boundary}")
        lines.append("")
        lines.append(
            f"Mappings: {s['mappings']} | mismatches: {s['mismatches']} | "
            f"resolved-in-bridge: {s['resolved_in_bridge']} | "
            f"recorded-in-todo: {s['recorded_in_todo']}"
        )
        lines.append("")
        if not rows:
            lines.append("(no rows)")
            lines.append("")
            continue
        lines.append("| source | target | kind | resolution | todo_ref | note |")
        lines.append("|---|---|---|---|---|---|")
        for r in rows:
            note = r.note.replace("|", "\\|").replace("\n", " ")
            lines.append(
                f"| `{r.source}` | `{r.target}` | {r.kind} | "
                f"{r.resolution} | {r.todo_ref or '-'} | {note} |"
            )
        lines.append("")

    total = len(report.rows)
    mismatches = sum(1 for r in report.rows if r.kind != "direct")
    resolved = sum(
        1 for r in report.rows if r.kind != "direct" and r.resolution == "resolved-in-bridge"
    )
    recorded = sum(
        1 for r in report.rows if r.kind != "direct" and r.resolution == "recorded-in-todo"
    )
    lines.append("## Summary")
    lines.append("")
    lines.append(
        f"{total} mappings across {len(BOUNDARY_ORDER)} boundaries: "
        f"{mismatches} mismatches - {resolved} resolved in a bridge, "
        f"{recorded} recorded in TODO.md. "
        + (
            "AC7 invariant holds."
            if report.all_mismatches_resolved_or_recorded
            else "AC7 invariant VIOLATED."
        )
    )
    lines.append("")
    return "\n".join(lines)

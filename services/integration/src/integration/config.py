"""Wiring configuration for the integration harness (task R6, R14).

This config wires paths, the scenario and the outputs ONLY. Every
threshold, version and boundary stays inside each sibling module's own
config - the harness does not re-define them. All relative paths resolve
against this config file's directory (the sibling convention).

An invalid config raises :class:`IntegrationConfigError` listing every
problem at once (E2 discipline: the CLI maps it to exit 2; no silent
defaults).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

import yaml

SCHEMA_VERSION = "astra.integration.config.v1"

#: The only deterministic scenario the harness implements (task R2 step
#: 5: pick one, document it, assert the expected triage outcome).
VALID_SCENARIOS = ("no_match_everywhere",)

#: Phase 2 FITS bridge (Option A): where the chain starts. The default
#: keeps the pinned baseline (diffextract's own FITS fixtures); "adapter"
#: runs the replay adapter as step 0 and feeds diffextract from its
#: deterministic FITS cutouts (PHASE2_FITS_BRIDGE_SCOPE.md).
VALID_CHAIN_ENTRIES = ("diffextract_fixture", "adapter")


class IntegrationConfigError(ValueError):
    """Raised for any invalid integration configuration (CLI exits 2)."""


@dataclass(frozen=True)
class IntegrationConfig:
    """Resolved, validated wiring configuration."""

    base_dir: Path
    scenario: str
    run_clock: datetime
    diffextract_config: Path
    anomaly_config: Path
    crossmatch_config: Path
    triage_config: Path
    avsc_schema: Path
    science: Path
    reference_stack: Path
    clean_science: Path
    catalog_dir: Path
    lightcurve_template: Path
    ground_truth: Path
    anomaly_models_dir: Path
    anomaly_calibration_path: Path
    anomaly_embeddings_path: Path
    crossmatch_fixture_dir: Path
    outputs_dir: Path
    candidate_out: Path
    compat_report_out: Path
    crossmatch_candidate_out: Path
    triage_candidate_out: Path
    triage_crossmatch_out: Path
    node_executable: str
    node_tsx: Path
    validate_script: Path
    raw: dict[str, Any]
    # Phase 2 FITS bridge (Option A): chain-entry selection + adapter
    # wiring. Defaults keep the pinned baseline behavior; load_config
    # populates the adapter paths (defaults point at the sibling adapter
    # package). They are required (non-None) when chain_entry == "adapter"
    # (validated at load time).
    chain_entry: str = "diffextract_fixture"
    adapter_config: Path | None = None
    adapter_replay_dir: Path | None = None
    adapter_venv_python: Path | None = None

    @property
    def config_hash(self) -> str:
        """Canonical SHA-256 of the raw wiring config (Appendix B.3
        canonicalization - reuses anomaly's own hasher, never a second
        implementation). Recorded in the candidate extension block."""
        from anomaly.feature_hash import canonical_sha256

        return canonical_sha256(self.raw)


def _require_path(raw: dict[str, Any], section: str, key: str, errors: list[str]) -> Any:
    value = (raw.get(section) or {}).get(key) if isinstance(raw.get(section), dict) else None
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{section}.{key}: must be a non-empty path string")
        return None
    return value.strip()


_T = TypeVar("_T")


def _need(value: _T | None, name: str) -> _T:
    """Non-None guard. Validation already ran (every None case appended an
    error and raised); this documents the invariant for the type checker
    (no per-argument type: ignore comments - ty does not honor them) and
    doubles as a defensive runtime guard."""
    if value is None:
        raise IntegrationConfigError(f"internal: unresolved config value {name!r}")
    return value


def _platform_venv_python(p: Path | None) -> Path | None:
    """Re-base a configured venv interpreter path onto the current OS.

    config.example.yaml's default adapter ``venv_python`` is a WINDOWS path
    (``../ingest/rapid_replay_adapter/.venv/Scripts/python.exe`` - the file's
    own comment notes this). ``uv sync`` on POSIX runners creates
    ``.venv/bin/python`` instead, so the configured value must be re-based per
    platform or the adapter pipeline step fails on Linux with "adapter venv
    python not found" (CI run #6, 2026-12-17). The venv DIRECTORY is the
    stable part; only the interpreter suffix is OS-specific.
    """
    if p is None:
        return None
    path = Path(p)
    if os.name == "nt":
        if path.parent.name == "bin" and path.name == "python":
            return path.parent.parent / "Scripts" / "python.exe"
        return path
    if path.parent.name == "Scripts" and path.name == "python.exe":
        return path.parent.parent / "bin" / "python"
    return path


def load_config(path: str | Path) -> IntegrationConfig:
    """Load and validate the integration config. Raises
    :class:`IntegrationConfigError` listing every problem at once."""
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise IntegrationConfigError(f"{path}: invalid YAML: {exc}") from exc
    except OSError as exc:
        raise IntegrationConfigError(f"{path}: cannot read config: {exc}") from exc
    if not isinstance(raw, dict):
        raise IntegrationConfigError(f"{path}: config root must be a mapping")

    errors: list[str] = []
    base_dir = path.parent

    if raw.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version: expected {SCHEMA_VERSION!r}, got {raw.get('schema_version')!r}")

    scenario = raw.get("scenario")
    if scenario not in VALID_SCENARIOS:
        errors.append(f"scenario: must be one of {VALID_SCENARIOS}, got {scenario!r}")

    run_clock_raw = raw.get("run_clock")
    run_clock: datetime | None = None
    if not isinstance(run_clock_raw, str) or not run_clock_raw.strip():
        errors.append("run_clock: must be an ISO-8601 timestamp string")
    else:
        try:
            run_clock = datetime.fromisoformat(run_clock_raw.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            errors.append(f"run_clock: not ISO-8601: {run_clock_raw!r}")
            run_clock = None

    def rp(section: str, key: str) -> Path | None:
        value = _require_path(raw, section, key, errors)
        if value is None:
            return None
        p = Path(value)
        return p if p.is_absolute() else (base_dir / p).resolve()

    diffextract_config = rp("sibling_configs", "diffextract")
    anomaly_config = rp("sibling_configs", "anomaly")
    crossmatch_config = rp("sibling_configs", "crossmatch")
    triage_config = rp("sibling_configs", "triage")

    avsc_schema = rp("fixtures", "avsc_schema")
    science = rp("fixtures", "science")
    reference_stack = rp("fixtures", "reference_stack")
    clean_science = rp("fixtures", "clean_science")
    catalog_dir = rp("fixtures", "catalog_dir")
    lightcurve_template = rp("fixtures", "lightcurve_template")
    ground_truth = rp("fixtures", "ground_truth")

    models_dir = rp("anomaly_fixture_overrides", "models_dir")
    calibration_path = rp("anomaly_fixture_overrides", "calibration_path")
    embeddings_path = rp("anomaly_fixture_overrides", "embeddings_path")

    crossmatch_fixture_dir = raw.get("crossmatch_fixture_dir")
    if not isinstance(crossmatch_fixture_dir, str) or not crossmatch_fixture_dir.strip():
        errors.append("crossmatch_fixture_dir: must be a non-empty path string")
        crossmatch_fixture_dir = None
    else:
        p = Path(crossmatch_fixture_dir.strip())
        crossmatch_fixture_dir = (p if p.is_absolute() else (base_dir / p).resolve())

    outputs_dir = rp("outputs", "dir")
    candidate_out = rp("outputs", "candidate")
    compat_report_out = rp("outputs", "compatibility_report")
    crossmatch_candidate_out = rp("outputs", "crossmatch_candidate")
    triage_candidate_out = rp("outputs", "triage_candidate")
    triage_crossmatch_out = rp("outputs", "triage_crossmatch")

    node_executable = raw.get("node", {}).get("executable") if isinstance(raw.get("node"), dict) else None
    if not isinstance(node_executable, str) or not node_executable.strip():
        errors.append("node.executable: must be a non-empty string")
        node_executable = None
    node_tsx = rp("node", "tsx")
    validate_script = rp("node", "validate_script")

    # Phase 2 FITS bridge (Option A): chain entry + adapter wiring. The
    # adapter section is OPTIONAL (defaults point at the sibling adapter
    # package); chain_entry defaults to the pinned baseline.
    chain_entry = raw.get("chain_entry", "diffextract_fixture")
    if chain_entry not in VALID_CHAIN_ENTRIES:
        errors.append(f"chain_entry: must be one of {VALID_CHAIN_ENTRIES}, got {chain_entry!r}")
        chain_entry = None
    adapter_section = raw.get("adapter")
    if adapter_section is None:
        adapter_section = {}
    if not isinstance(adapter_section, dict):
        errors.append("adapter: must be a mapping when present")
        adapter_section = {}

    def rp_adapter(key: str) -> Path | None:
        value = adapter_section.get(key)
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            errors.append(f"adapter.{key}: must be a non-empty path string when present")
            return None
        p = Path(value.strip())
        return p if p.is_absolute() else (base_dir / p).resolve()

    adapter_root = base_dir.parent / "ingest" / "rapid_replay_adapter"
    venv_default = (
        adapter_root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )
    adapter_config = rp_adapter("config") or (adapter_root / "config.example.yaml")
    adapter_replay_dir = rp_adapter("replay_dir") or (adapter_root / "tests" / "fixtures")
    adapter_venv_python = _platform_venv_python(rp_adapter("venv_python") or venv_default)

    if chain_entry == "adapter":
        for name, p in (
            ("adapter.config", adapter_config),
            ("adapter.replay_dir", adapter_replay_dir),
            ("adapter.venv_python", adapter_venv_python),
        ):
            if p is None or not Path(p).exists():
                errors.append(f"{name}: must exist when chain_entry is 'adapter' (got {p})")

    if errors:
        raise IntegrationConfigError(
            "invalid integration configuration:\n- " + "\n- ".join(dict.fromkeys(errors))
        )

    # Validation passed: every value is non-None (each None case appended
    # an error and raised above). Output file names resolve against
    # outputs.dir.
    def out_path(value: Path | None, name: str) -> Path:
        v = _need(value, name)
        return v if v.is_absolute() else _need(outputs_dir, "outputs.dir") / v.name

    return IntegrationConfig(
        base_dir=base_dir,
        scenario=str(scenario),
        run_clock=_need(run_clock, "run_clock"),
        diffextract_config=_need(diffextract_config, "sibling_configs.diffextract"),
        anomaly_config=_need(anomaly_config, "sibling_configs.anomaly"),
        crossmatch_config=_need(crossmatch_config, "sibling_configs.crossmatch"),
        triage_config=_need(triage_config, "sibling_configs.triage"),
        avsc_schema=_need(avsc_schema, "fixtures.avsc_schema"),
        science=_need(science, "fixtures.science"),
        reference_stack=_need(reference_stack, "fixtures.reference_stack"),
        clean_science=_need(clean_science, "fixtures.clean_science"),
        catalog_dir=_need(catalog_dir, "fixtures.catalog_dir"),
        lightcurve_template=_need(lightcurve_template, "fixtures.lightcurve_template"),
        ground_truth=_need(ground_truth, "fixtures.ground_truth"),
        anomaly_models_dir=_need(models_dir, "anomaly_fixture_overrides.models_dir"),
        anomaly_calibration_path=_need(calibration_path, "anomaly_fixture_overrides.calibration_path"),
        anomaly_embeddings_path=_need(embeddings_path, "anomaly_fixture_overrides.embeddings_path"),
        crossmatch_fixture_dir=_need(crossmatch_fixture_dir, "crossmatch_fixture_dir"),
        outputs_dir=_need(outputs_dir, "outputs.dir"),
        candidate_out=out_path(candidate_out, "outputs.candidate"),
        compat_report_out=out_path(compat_report_out, "outputs.compatibility_report"),
        crossmatch_candidate_out=out_path(crossmatch_candidate_out, "outputs.crossmatch_candidate"),
        triage_candidate_out=out_path(triage_candidate_out, "outputs.triage_candidate"),
        triage_crossmatch_out=out_path(triage_crossmatch_out, "outputs.triage_crossmatch"),
        node_executable=str(node_executable),
        node_tsx=_need(node_tsx, "node.tsx"),
        validate_script=_need(validate_script, "node.validate_script"),
        raw=raw,
        chain_entry=str(chain_entry),
        adapter_config=adapter_config,
        adapter_replay_dir=adapter_replay_dir,
        adapter_venv_python=adapter_venv_python,
    )

"""Config loader tests (R14): every path/policy value lives in YAML."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from reporting.config import SCHEMA_VERSION, ConfigError, ReportingConfig

SERVICE_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = SERVICE_ROOT / "config.example.yaml"


def _write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "c.yaml"
    p.write_text(textwrap.dedent(text), encoding="utf-8")
    return p


def test_example_config_loads(config):
    assert config.schema_version == SCHEMA_VERSION
    assert config.paths.fixtures_dir.name == "fixtures"
    assert config.paths.fixtures_dir.is_dir()
    assert config.paths.registry_stub.is_file()
    assert config.report.report_type == "DISCOVERY_CANDIDATE"
    assert config.report.defaults.observatory == "Roman simulated validation product"
    assert config.report.defaults.instrument == "WFI"
    assert config.voevent.role == "TEST"
    assert config.naming.default_year == 2026
    assert config.naming.min_sequence_width == 6
    assert config.pdf.page_width_pt == 612
    assert config.pdf.page_height_pt == 792


def test_missing_file_raises(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        ReportingConfig.load(tmp_path / "nope.yaml")


def test_bad_yaml_raises(tmp_path):
    p = _write(tmp_path, "schema_version: [unclosed\n")
    with pytest.raises(ConfigError, match="parse error"):
        ReportingConfig.load(p)


def test_root_not_mapping_raises(tmp_path):
    p = _write(tmp_path, "- a\n- b\n")
    with pytest.raises(ConfigError, match="root must be a mapping"):
        ReportingConfig.load(p)


def test_unsupported_schema_version(tmp_path):
    p = _write(tmp_path, "schema_version: astra.other.v1\n")
    with pytest.raises(ConfigError, match="unsupported schema_version"):
        ReportingConfig.load(p)


def test_missing_section_raises(tmp_path):
    p = _write(
        tmp_path,
        """
        schema_version: astra.reporting.config.v1
        paths:
          fixtures_dir: tests/fixtures
          registry_stub: tests/fixtures/registry_stub/existing_designations.json
          out_dir: out
        """,
    )
    with pytest.raises(ConfigError, match="missing or non-mapping section 'report'"):
        ReportingConfig.load(p)


def test_missing_required_key_raises(tmp_path):
    p = _write(
        tmp_path,
        """
        schema_version: astra.reporting.config.v1
        paths:
          fixtures_dir: tests/fixtures
          registry_stub: tests/fixtures/registry_stub/existing_designations.json
        """,
    )
    with pytest.raises(ConfigError, match="missing required key 'paths.out_dir'"):
        ReportingConfig.load(p)


def test_relative_paths_resolve_against_config_dir(tmp_path):
    text = EXAMPLE.read_text(encoding="utf-8").replace(
        "out_dir: out", "out_dir: rel_out", 1
    )
    p = tmp_path / "c.yaml"
    p.write_text(text, encoding="utf-8")
    cfg = ReportingConfig.load(p)
    assert cfg.paths.out_dir == (tmp_path / "rel_out").resolve()
    # fixtures_dir/registry_stub also resolve under the config dir
    assert cfg.paths.fixtures_dir == (tmp_path / "tests/fixtures").resolve()
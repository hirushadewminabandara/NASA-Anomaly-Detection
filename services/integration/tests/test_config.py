"""Config tests (task R5): the example config loads; every invalid shape
raises IntegrationConfigError listing every problem at once (the CLI maps
it to exit 2 - no silent defaults)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from integration.config import SCHEMA_VERSION, IntegrationConfigError, load_config

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.yaml"


def load_mutated(tmp_path: Path, mutate) -> object:
    """Load the example config with one mutation applied."""
    raw = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    mutate(raw)
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return load_config(p)


def test_example_config_loads(cfg):
    assert cfg.scenario == "no_match_everywhere"
    assert cfg.run_clock.tzinfo is not None
    for path in (
        cfg.diffextract_config, cfg.anomaly_config, cfg.crossmatch_config,
        cfg.triage_config, cfg.avsc_schema, cfg.science, cfg.reference_stack,
        cfg.clean_science, cfg.catalog_dir, cfg.lightcurve_template,
        cfg.ground_truth, cfg.node_tsx, cfg.validate_script,
    ):
        assert path.is_absolute()
    assert len(cfg.config_hash) == 64
    int(cfg.config_hash, 16)  # hex


def test_bad_schema_version(tmp_path):
    with pytest.raises(IntegrationConfigError, match="schema_version"):
        load_mutated(tmp_path, lambda raw: raw.__setitem__("schema_version", "wrong.v9"))


def test_unknown_scenario(tmp_path):
    with pytest.raises(IntegrationConfigError, match="scenario"):
        load_mutated(tmp_path, lambda raw: raw.__setitem__("scenario", "some_other_scenario"))


def test_bad_run_clock(tmp_path):
    with pytest.raises(IntegrationConfigError, match="run_clock"):
        load_mutated(tmp_path, lambda raw: raw.__setitem__("run_clock", "not-a-date"))


def test_missing_sections_lists_every_problem(tmp_path):
    """An empty config raises listing schema_version, scenario, run_clock
    and every required path at once (E2 discipline)."""
    with pytest.raises(IntegrationConfigError) as excinfo:
        load_mutated(tmp_path, lambda raw: raw.clear())
    message = str(excinfo.value)
    for expected in ("schema_version", "scenario", "run_clock",
                     "sibling_configs.diffextract", "fixtures.science",
                     "anomaly_fixture_overrides.models_dir",
                     "crossmatch_fixture_dir", "outputs.dir", "node.tsx"):
        assert expected in message, f"missing from the error list: {expected}"


def test_invalid_yaml(tmp_path):
    p = tmp_path / "broken.yaml"
    p.write_text("schema_version: [unclosed\n  bad: : :", encoding="utf-8")
    with pytest.raises(IntegrationConfigError, match="YAML"):
        load_config(p)


def test_config_hash_stable_and_content_sensitive(cfg, tmp_path):
    again = load_config(EXAMPLE)
    assert again.config_hash == cfg.config_hash
    mutated = load_mutated(
        tmp_path, lambda raw: raw.__setitem__("run_clock", "2027-01-01T00:00:00Z")
    )
    assert mutated.config_hash != cfg.config_hash


def test_scenario_pinned_to_valid_set():
    from integration.config import VALID_SCENARIOS

    assert VALID_SCENARIOS == ("no_match_everywhere",)
    assert SCHEMA_VERSION == "astra.integration.config.v1"

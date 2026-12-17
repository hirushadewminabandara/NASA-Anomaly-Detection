"""Config loader tests (R12 config-driven; CLI exit-2 contract).

Asserts the parent-fixed §3.8 values land in the typed config exactly as
specified, and that invalid/incomplete configs raise ``ConfigError`` (which
the CLI maps to exit 2 - no silent defaults).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from exoplanet.config import SCHEMA_VERSION, ConfigError, ExoplanetConfig

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.example.yaml"


def test_example_config_loads_with_expected_schema():
    cfg = ExoplanetConfig.load(CONFIG_PATH)
    assert cfg.schema_version == SCHEMA_VERSION == "astra.exoplanet.config.v1"
    assert cfg.base_dir == CONFIG_PATH.parent


def test_parent_fixed_thresholds_match_section_3_8(config):
    b, t, v = config.bls, config.tls, config.vetting
    c, r = config.classifier, config.registry
    # §3.8 item 2: BLS initial gates + search ranges
    assert b.sde_min == 7.0
    assert b.depth_snr_min == 8.0
    assert b.min_transits == 3
    assert b.min_transits_review == 2
    assert b.period_min_days == 0.5
    assert b.period_max_cap_days == 1000.0
    assert b.duration_min_days == 0.04
    assert b.duration_max_days == 0.30
    # §3.8 item 3: TLS corroboration gate + harmonics (1:1, 1:2, 2:1)
    assert t.sde_min == 7.1
    assert t.harmonics == [1.0, 0.5, 2.0]
    # §3.8 item 4: odd/even bands + secondary-eclipse rejection
    assert v.odd_even_pass == 3.0
    assert v.odd_even_review == 5.0
    assert v.secondary_eclipse_reject == 5.0
    # §3.8 item 5: centroid bands
    assert v.centroid_pass == 3.0
    assert v.centroid_ambiguous == 5.0
    # §3.8 item 6: Gaia 60 arcsec neighborhood for TESS
    assert v.contamination_radius_arcsec == 60.0
    # §3.8 item 7: classifier escalation threshold + five labels
    assert c.p_planet_candidate_threshold == 0.80
    assert set(c.labels) == {
        "PLANET_CANDIDATE", "ECLIPSING_BINARY", "BACKGROUND_EB",
        "STELLAR_VARIABILITY", "INSTRUMENTAL",
    }
    # registry likelihood tolerance + tier boundaries (mirror crossmatch)
    assert r.period_tolerance_sigma == 5.0
    assert r.period_tolerance_frac == 1.0e-4
    assert (r.tier_confirmed, r.tier_probable, r.tier_ambiguous) == (0.995, 0.90, 0.10)
    assert r.harmonics == [1.0, 0.5, 2.0]
    assert set(r.sources) == {"nasa_exoplanet_archive", "tess_eb", "toi_koi"}
    # §3.8 item 1: flatten window >= 5x max trial duration
    assert config.preprocessing.flatten_window_min_factor == 5
    # §3.8 item 1: raw columns retained
    assert "timecorr" in config.preprocessing.retain_raw_columns
    assert "quality" in config.preprocessing.retain_raw_columns


def test_missing_section_raises_config_error():
    bad_text = (
        "schema_version: astra.exoplanet.config.v1\n"
        "mission_defaults:\n  mission: TESS\n"
    )
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "bad.yaml"
        p.write_text(bad_text, encoding="utf-8")
        with pytest.raises(ConfigError, match="missing"):
            ExoplanetConfig.load(p)


def test_missing_inner_key_raises_config_error():
    text = CONFIG_PATH.read_text(encoding="utf-8").replace(
        "sde_min: 7.0", "# sde_min deliberately removed\n", 1
    )
    assert "sde_min: 7.0" not in text
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "broken.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigError, match="bls.sde_min"):
            ExoplanetConfig.load(p)


def test_bad_schema_version_raises_config_error():
    text = CONFIG_PATH.read_text(encoding="utf-8").replace(
        "schema_version: astra.exoplanet.config.v1",
        "schema_version: astra.exoplanet.config.v999",
        1,
    )
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "wrong.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigError, match="schema_version"):
            ExoplanetConfig.load(p)


def test_missing_file_raises_config_error():
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        with pytest.raises(ConfigError, match="not found"):
            ExoplanetConfig.load(Path(td) / "nope.yaml")


def test_relative_paths_resolve_against_config_dir():
    text = CONFIG_PATH.read_text(encoding="utf-8").replace(
        "fixtures_dir: tests/fixtures\n  output_dir: out",
        "fixtures_dir: some/rel/dir\n  output_dir: out2",
        1,
    )
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "cfg.yaml"
        p.write_text(text, encoding="utf-8")
        cfg = ExoplanetConfig.load(p)
        assert cfg.paths.fixtures_dir == cfg.base_dir / "some" / "rel" / "dir"
        assert cfg.paths.output_dir == cfg.base_dir / "out2"
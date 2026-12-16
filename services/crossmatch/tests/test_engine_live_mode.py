"""Engine live-mode end-to-end (mock HTTP server) + fixture-mode regression.

The engine is mode-transparent: ``build_adapters`` selects the fixture or
live adapter per catalog from ``CatalogConfig.mode``. These tests prove
(a) a config with gaia_dr4 + simbad in live mode runs the full engine
against the offline mock server and yields the expected result shape, and
(b) the default fixture path is byte-for-byte unchanged (the 60 existing
tests are the primary regression; this is the mode-selection check).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from conftest import CONFIG_PATH, NOMATCH_ID, candidate_path
from crossmatch.adapter_protocol import CoverageState, TERMINAL_COVERAGE_STATES
from crossmatch.adapters import FixtureCatalogAdapter, build_adapters
from crossmatch.config import CrossmatchConfig, LiveSettings
from crossmatch.engine import crossmatch_candidate, load_candidate
from live_mock import MockResponse, MockTapServer

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "live"


def _votable(fields: list[tuple[str, str]], row_values: list[str]) -> bytes:
    field_xml = "\n".join(f'<FIELD name="{n}" datatype="{t}"/>' for n, t in fields)
    row_xml = "<TR>" + "".join(f"<TD>{v}</TD>" for v in row_values) + "</TR>"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<VOTABLE version="1.4" xmlns="http://www.ivoa.net/xml/VOTable/v1.4">\n'
        '  <RESOURCE type="results"><TABLE>\n'
        f"{field_xml}\n"
        f"    <DATA><TABLEDATA>{row_xml}</TABLEDATA></DATA>\n"
        "  </TABLE></RESOURCE>\n"
        "</VOTABLE>\n"
    ).encode("utf-8")


def _gaia_votable_for(ra: float, dec: float) -> bytes:
    # One source ~0.5" from the candidate position (inside the 1.5" aperture).
    return _votable(
        [("source_id", "char"), ("ra", "double"), ("dec", "double"), ("parallax", "double"),
         ("parallax_error", "double"), ("pmra", "double"), ("pmdec", "double"),
         ("pmra_error", "double"), ("pmdec_error", "double"), ("phot_g_mean_mag", "double"),
         ("ref_epoch", "double")],
        ["4273057936587503104", f"{ra + 0.0001:.9f}", f"{dec + 0.0001:.9f}", "0.5", "0.03",
         "-10.5", "-20.25", "0.05", "0.06", "15.5", "2017.5"],
    )


def _simbad_votable_for(ra: float, dec: float) -> bytes:
    # One star ~0.8" from the candidate position (inside the 5" aperture).
    return _votable(
        [("main_id", "char"), ("ra", "double"), ("dec", "double"), ("otype", "char"),
         ("main_type", "char")],
        ["NAME ENGINE-TEST", f"{ra + 0.0002:.9f}", f"{dec + 0.0001:.9f}", "*", "Star"],
    )


def test_engine_live_mode_gaia_simbad() -> None:
    with MockTapServer([]) as server:
        config = CrossmatchConfig.load(CONFIG_PATH)
        candidate = load_candidate(candidate_path(NOMATCH_ID))
        ra, dec = candidate.position.ra_deg, candidate.position.dec_deg
        # Script the mock AFTER the candidate position is known: the VOTable
        # rows sit inside the live apertures at the candidate's real position.
        server._plan.extend([  # noqa: SLF001 - test-only scripting
            MockResponse(body=_gaia_votable_for(ra, dec)),
            MockResponse(body=_simbad_votable_for(ra, dec)),
        ])
        live_gaia = LiveSettings(endpoint=server.endpoint, table="gaiadr4.gaia_source", release="DR4")
        live_simbad = LiveSettings(endpoint=server.endpoint, table="simbad.basic", release="simbad-live")
        config.catalogs["gaia_dr4"] = replace(config.catalogs["gaia_dr4"], mode="live", live=live_gaia)
        config.catalogs["simbad"] = replace(config.catalogs["simbad"], mode="live", live=live_simbad)

        result = crossmatch_candidate(candidate, config)

        by_key = {o.key: o for o in result.catalog_results}
        # The two live catalogs returned live-derived states from the mock.
        assert by_key["gaia_dr4"].coverage_state is CoverageState.MATCHED
        assert by_key["simbad"].coverage_state is CoverageState.MATCHED
        # The other four catalogs stayed on the fixture path and are terminal.
        for key in ("twomass", "allwise", "ned", "mpc"):
            assert by_key[key].coverage_state in TERMINAL_COVERAGE_STATES
        # Exactly two live sync requests hit the mock server.
        assert len(server.requests) == 2
        assert all(r["path"] == "/tap/sync" for r in server.requests)
        # The result shape is intact.
        payload = result.to_dict()
        assert set(payload) == {
            "candidate_id",
            "maximum_identity_tier",
            "known_object_probability",
            "coverage_utility",
            "required_queries_terminal",
            "solar_system_screen",
            "evidence_state",
            "algorithm_version",
            "catalog_results",
        }
        assert len(payload["catalog_results"]) == 6


def test_engine_fixture_mode_regression() -> None:
    config = CrossmatchConfig.load(CONFIG_PATH)
    adapters = build_adapters(config)
    assert all(isinstance(a, FixtureCatalogAdapter) for a in adapters.values())

    candidate = load_candidate(candidate_path(NOMATCH_ID))
    result = crossmatch_candidate(candidate, config)
    by_key = {o.key: o for o in result.catalog_results}
    assert by_key["gaia_dr4"].coverage_state in TERMINAL_COVERAGE_STATES
    assert len(result.catalog_results) == 6

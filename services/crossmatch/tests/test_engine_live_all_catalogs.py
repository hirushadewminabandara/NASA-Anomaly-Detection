"""Engine live-mode tests across ALL 6 catalogs (mock HTTP server, AC6).

Covers: all-6-live end-to-end (result shape, MPC screen mapping), the NED
aggregator rule verified at engine level (NED contributes nothing to the
known logit when the underlying catalog already matched - the observable is
``known_object_probability``), and a mixed-mode run (1 live + 5 fixture).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from conftest import CONFIG_PATH, NOMATCH_ID, candidate_path
from crossmatch.adapter_protocol import CoverageState
from crossmatch.config import CrossmatchConfig, LiveSettings
from crossmatch.dependency_groups import aggregator_suppressed
from crossmatch.engine import crossmatch_candidate, load_candidate
from live_mock import MockResponse, MockTapServer
from test_engine_live_mode import _gaia_votable_for, _simbad_votable_for, _votable

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "live"

ALL_KEYS = ("gaia_dr4", "twomass", "allwise", "ned", "simbad", "mpc")


def _twomass_votable_for(ra: float, dec: float) -> bytes:
    return _votable(
        [("designation", "char"), ("ra", "double"), ("dec", "double"),
         ("j_m", "double"), ("h_m", "double"), ("k_m", "double")],
        ["J10000001+0200002", f"{ra + 0.0001:.9f}", f"{dec + 0.0001:.9f}",
         "15.2", "14.8", "14.5"],
    )


def _allwise_votable_for(ra: float, dec: float) -> bytes:
    return _votable(
        [("designation", "char"), ("ra", "double"), ("dec", "double"),
         ("w1mpro", "double"), ("w2mpro", "double")],
        ["J10000002+0200004", f"{ra + 0.0002:.9f}", f"{dec + 0.0001:.9f}",
         "13.5", "12.9"],
    )


def _ned_votable_for(ra: float, dec: float) -> bytes:
    return _votable(
        [("prefname", "char"), ("ra", "double"), ("dec", "double"),
         ("prefphytype", "char"), ("z", "double")],
        ["NGC 1234", f"{ra + 0.0002:.9f}", f"{dec + 0.0002:.9f}", "G", "0.0123"],
    )


def _empty_votable(fields: list[tuple[str, str]]) -> bytes:
    """A valid VOTable with ZERO <TR> rows (an empty TABLEDATA). The shared
    _votable helper always wraps a row, so empties are built here directly -
    an empty <TR></TR> would parse as one row dict and trip the required-
    column drift check instead of yielding a clean NO_MATCH."""
    field_xml = "\n".join(f'<FIELD name="{n}" datatype="{t}"/>' for n, t in fields)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<VOTABLE version="1.4" xmlns="http://www.ivoa.net/xml/VOTable/v1.4">\n'
        '  <RESOURCE type="results"><TABLE>\n'
        f"{field_xml}\n"
        "    <DATA><TABLEDATA></TABLEDATA></DATA>\n"
        "  </TABLE></RESOURCE>\n"
        "</VOTABLE>\n"
    ).encode("utf-8")


TWOMASS_FIELDS = [("designation", "char"), ("ra", "double"), ("dec", "double"),
                  ("j_m", "double"), ("h_m", "double"), ("k_m", "double")]
ALLWISE_FIELDS = [("designation", "char"), ("ra", "double"), ("dec", "double"),
                  ("w1mpro", "double"), ("w2mpro", "double")]
NED_FIELDS = [("prefname", "char"), ("ra", "double"), ("dec", "double"),
              ("prefphytype", "char"), ("z", "double")]


def _live_config(server_endpoint: str, catalogs: dict[str, LiveSettings]) -> CrossmatchConfig:
    config = CrossmatchConfig.load(CONFIG_PATH)
    for key, live in catalogs.items():
        config.catalogs[key] = replace(config.catalogs[key], mode="live", live=live)
    return config


def test_all_six_catalogs_live_end_to_end() -> None:
    """All 6 catalogs in live mode: the engine runs end-to-end against the
    mock server. MPC has no designation wired (engine passes ""), so it
    takes the no-HTTP SCREENING_UNAVAILABLE path - 5 TAP requests total."""
    with MockTapServer([]) as server:
        candidate = load_candidate(candidate_path(NOMATCH_ID))
        ra, dec = candidate.position.ra_deg, candidate.position.dec_deg
        # Script the mock in required_catalogs order: gaia, twomass, allwise,
        # ned, simbad (MPC issues no request without a designation).
        server._plan.extend([  # noqa: SLF001 - test-only scripting
            MockResponse(body=_gaia_votable_for(ra, dec)),
            MockResponse(body=_twomass_votable_for(ra, dec)),
            MockResponse(body=_allwise_votable_for(ra, dec)),
            MockResponse(body=_ned_votable_for(ra, dec)),
            MockResponse(body=_simbad_votable_for(ra, dec)),
        ])
        live = {
            key: LiveSettings(endpoint=server.endpoint)
            for key in ALL_KEYS
        }
        live["gaia_dr4"] = LiveSettings(endpoint=server.endpoint, table="gaiadr4.gaia_source", release="DR4")
        live["simbad"] = LiveSettings(endpoint=server.endpoint, table="simbad.basic", release="simbad-live")
        live["mpc"] = LiveSettings(endpoint=server.endpoint, release="mpc-live", snapshot_max_age_h=24.0)
        config = _live_config(server.endpoint, live)

        result = crossmatch_candidate(candidate, config)

        by_key = {o.key: o for o in result.catalog_results}
        for key in ("gaia_dr4", "twomass", "allwise", "ned", "simbad"):
            assert by_key[key].coverage_state is CoverageState.MATCHED, key
        # MPC: no designation -> QUERY_FAILED -> engine maps to
        # SCREENING_UNAVAILABLE (never automatic clearance, parent 3.2).
        assert by_key["mpc"].coverage_state is CoverageState.QUERY_FAILED
        assert result.solar_system_screen == "SCREENING_UNAVAILABLE"
        assert len(server.requests) == 5
        assert all(r["path"] == "/tap/sync" for r in server.requests)
        payload = result.to_dict()
        assert len(payload["catalog_results"]) == 6
        assert set(payload) == {
            "candidate_id", "maximum_identity_tier", "known_object_probability",
            "coverage_utility", "required_queries_terminal", "solar_system_screen",
            "evidence_state", "algorithm_version", "catalog_results",
        }


def test_ned_aggregator_rule_not_double_counted() -> None:
    """Parent 3.7: NED contributes no additional independent likelihood when
    its underlying source catalog already matched. Observable: with Gaia
    matched, NED matched vs NED no-match yield the SAME known_object_probability
    (NED's LR is zeroed by the engine's aggregator suppression)."""
    candidate = load_candidate(candidate_path(NOMATCH_ID))
    ra, dec = candidate.position.ra_deg, candidate.position.dec_deg
    gaia_match = _gaia_votable_for(ra, dec)
    gaia_empty = _empty_votable(
        [("source_id", "char"), ("ra", "double"), ("dec", "double"),
         ("parallax", "double"), ("parallax_error", "double"), ("pmra", "double"),
         ("pmdec", "double"), ("pmra_error", "double"), ("pmdec_error", "double"),
         ("phot_g_mean_mag", "double"), ("ref_epoch", "double")]
    )
    ned_match = _ned_votable_for(ra, dec)
    ned_empty = _empty_votable(NED_FIELDS)
    twomass_empty = _empty_votable(TWOMASS_FIELDS)
    allwise_empty = _empty_votable(ALLWISE_FIELDS)
    simbad_empty = _empty_votable(
        [("main_id", "char"), ("ra", "double"), ("dec", "double"),
         ("otype", "char"), ("main_type", "char")]
    )

    live = {
        "gaia_dr4": LiveSettings(endpoint="", table="gaiadr4.gaia_source", release="DR4"),
        "twomass": LiveSettings(endpoint=""),
        "allwise": LiveSettings(endpoint=""),
        "ned": LiveSettings(endpoint="", table="objdir", release="ned-snapshot"),
        "simbad": LiveSettings(endpoint="", table="simbad.basic", release="simbad-live"),
        "mpc": LiveSettings(endpoint="", release="mpc-live"),
    }

    def run_with(gaia_body: bytes, ned_body: bytes) -> tuple[float, CoverageState]:
        with MockTapServer([
            MockResponse(body=gaia_body),      # gaia
            MockResponse(body=twomass_empty),  # twomass
            MockResponse(body=allwise_empty),  # allwise
            MockResponse(body=ned_body),       # ned
            MockResponse(body=simbad_empty),   # simbad
        ]) as server:
            live_now = {k: replace(v, endpoint=server.endpoint) for k, v in live.items()}
            config = _live_config(server.endpoint, live_now)
            result = crossmatch_candidate(candidate, config)
            by_key = {o.key: o for o in result.catalog_results}
            return result.known_object_probability, by_key["ned"].coverage_state

    prob_c, ned_state_c = run_with(gaia_match, ned_match)
    prob_d, ned_state_d = run_with(gaia_match, ned_empty)
    # Run C: NED MATCHED but SUPPRESSED (Gaia matched) -> the engine zeroes
    # NED's LR -> identical known_object_probability to run D (NED absent).
    assert ned_state_c is CoverageState.MATCHED
    assert ned_state_d is CoverageState.NO_MATCH_WITHIN_COVERAGE
    assert prob_c == pytest.approx(prob_d)

    # Mechanism assertion (magnitude-independent): the aggregator rule fires
    # exactly when an underlying catalog already matched.
    config = CrossmatchConfig.load(CONFIG_PATH)
    aggregators = {key for key, cfg in config.catalogs.items() if cfg.aggregator}
    assert aggregator_suppressed("ned", {"gaia_dr4", "ned"}, aggregators) is True
    assert aggregator_suppressed("ned", {"ned"}, aggregators) is False


def test_mixed_mode_one_live_five_fixture() -> None:
    """Mixed mode: Gaia live (mock), the other five on the fixture path."""
    with MockTapServer([]) as server:
        candidate = load_candidate(candidate_path(NOMATCH_ID))
        ra, dec = candidate.position.ra_deg, candidate.position.dec_deg
        server._plan.append(MockResponse(body=_gaia_votable_for(ra, dec)))  # noqa: SLF001
        live = {"gaia_dr4": LiveSettings(endpoint=server.endpoint,
                                         table="gaiadr4.gaia_source", release="DR4")}
        config = _live_config(server.endpoint, live)

        result = crossmatch_candidate(candidate, config)
        by_key = {o.key: o for o in result.catalog_results}
        assert by_key["gaia_dr4"].coverage_state is CoverageState.MATCHED
        # The five fixture catalogs ran on the fixture path (no live HTTP).
        assert len(server.requests) == 1
        for key in ("twomass", "allwise", "ned", "simbad", "mpc"):
            assert by_key[key].coverage_state in (
                CoverageState.MATCHED,
                CoverageState.NO_MATCH_WITHIN_COVERAGE,
                CoverageState.QUERY_FAILED,
                CoverageState.NOT_QUERIED,
                CoverageState.STALE_SNAPSHOT,
                CoverageState.OUTSIDE_FOOTPRINT,
                CoverageState.MASKED_OR_SHALLOW,
                CoverageState.BELOW_LOCAL_DEPTH,
            )

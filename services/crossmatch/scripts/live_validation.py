#!/usr/bin/env python3
"""Crossmatch live-catalog FIRST-LIVE-RUN validation (Prompt F, Step 2).

Queries the six live catalog adapters at 3C 273 (+ a negative control) through
the REAL code path: CrossmatchConfig live mode -> build_adapters -> query().
Does a best-effort TAP_SCHEMA discovery of the real table names first (the
whole point of a first-live-run: confirm Gaia/SIMBAD/IRSA/NED table names
against live metadata instead of the config placeholders).

Records, per catalog: endpoint, configured + discovered table, coverage_state,
match count, first-match keys, required-column outcome, and any error verbatim.
Rate limiting is the adapters' own (parent 3.2 budgets); this script issues one
small query per position, no bulk downloads.

Output: a small TEXT summary at <repo-root>/live-validation/crossmatch_live.txt
(no raw response bodies). Unit tests stay offline; this script is the live run.

Usage (from services/crossmatch):
    PYTHONPATH=src .venv/Scripts/python.exe scripts/live_validation.py
"""
from __future__ import annotations

import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent          # services/crossmatch/scripts
CROSSMATCH_DIR = SCRIPT_DIR.parent                     # services/crossmatch
REPO_ROOT = CROSSMATCH_DIR.parent.parent               # NASA repo root
CONFIG_EXAMPLE = CROSSMATCH_DIR / "config.example.yaml"
OUT_DIR = REPO_ROOT / "live-validation"
OUT_FILE = OUT_DIR / "crossmatch_live.txt"

from crossmatch.config import CrossmatchConfig, CatalogConfig, LiveSettings
from crossmatch.adapters import build_adapters
from crossmatch.adapter_protocol import (
    CandidatePosition, PositionCovariance, QueryConstraints,
)

USER_AGENT = "ASTRA-live-validation/1.0 (first-live-run; parent 3.2 budgets)"

# --- validation targets (parent 3.7 + task) ---------------------------------
TARGET_RA, TARGET_DEC = 187.277915, 2.052388      # 3C 273
NEG_RA, NEG_DEC = 210.0, -10.0                    # negative control
MPC_DESIGNATION = "Ceres"

# --- per-catalog live settings ----------------------------------------------
# NED TAP base URL discovered from NED docs (vo.ned.ipac.caltech.edu TAP guide):
#   https://ned.ipac.caltech.edu/tap  (sync), table objdir.
# Phase 1.5: real tables confirmed - 2MASS fp_psc, AllWISE allwise_p3as_psd,
# Gaia gaiadr3.gaia_source (DR3; DR4 not live for this adapter). NED objdir columns
# (prefname/prefphytype/z) are handled by the adapter. See PHASE2_LIVE_CATALOG_SCOPE.md.
LIVE_SETTINGS = {
    "gaia_dr4": dict(endpoint="https://gea.esac.esa.int/tap-server/tap",
                     table="gaiadr3.gaia_source", release="DR3",
                     rate=1.0, concurrency=1, snapshot_max_age_h=24.0,
                     discover=r"gaia.*source|source"),
    "simbad":   dict(endpoint="https://simbad.cds.unistra.fr/simbad/sim-tap",
                     table="simbad.basic", release="simbad-live",
                     rate=1.0, concurrency=1, snapshot_max_age_h=6.0,
                     discover=r"basic|ident"),
    "twomass":  dict(endpoint="https://irsa.ipac.caltech.edu/TAP",
                     table="fp_psc", release="2MASS-PSC",
                     rate=1.0, concurrency=1,
                     discover=r"2mass|twoima"),
    "allwise":  dict(endpoint="https://irsa.ipac.caltech.edu/TAP",
                     table="allwise_p3as_psd", release="AllWISE",
                     rate=1.0, concurrency=1,
                     discover=r"allwise|wise"),
    "ned":      dict(endpoint="https://ned.ipac.caltech.edu/tap",
                     table="objdir", release="ned-snapshot",
                     rate=1.0, concurrency=1, snapshot_max_age_h=24.0,
                     discover=r"objdir|object"),
    "mpc":      dict(endpoint="https://data.minorplanetcenter.net/api",
                     table=None, release="mpc-live",
                     rate=1.0, concurrency=1, snapshot_max_age_h=24.0,
                     discover=None),
}
# bounded retry for the validation run (do not hammer; parent 3.2/3.3)
TIMEOUT_S = 25.0
MAX_ATTEMPTS = 2

_lines: list[str] = []


def log(msg: str = "") -> None:
    print(msg)
    _lines.append(msg)


def now_mjd() -> float:
    """Current MJD (tool-computed at runtime, never guessed)."""
    dt = datetime.now(timezone.utc)
    y, m = dt.year, dt.month
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    jd = (int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + dt.day + b - 1524.5)
    jd += dt.hour / 24.0 + dt.minute / 1440.0 + dt.second / 86400.0
    return jd - 2400000.5


def discover_tables(endpoint: str, pattern: str | None) -> str:
    """Best-effort TAP_SCHEMA.tables discovery; record real table names."""
    if not pattern:
        return "n/a (non-TAP / JSON protocol)"
    try:
        adql = "SELECT table_name FROM TAP_SCHEMA.tables"
        url = endpoint.rstrip("/") + "/sync?" + urllib.parse.urlencode(
            {"request": "doQuery", "lang": "ADQL", "query": adql,
             "format": "votable", "MAXREC": "2000"})
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        # first <TD> of each <TR> is the table_name in TAP_SCHEMA.tables
        rows = re.split(r"<TR[\s>]", body)
        names = []
        for r in rows:
            m = re.search(r"<TD[^>]*>\s*([^<>]+?)\s*</TD>", r)
            if m:
                names.append(m.group(1).strip())
        matched = [n for n in names if re.search(pattern, n, re.I)]
        return (f"{len(names)} tables in TAP_SCHEMA; matching {pattern!r}: "
                f"{matched[:15] if matched else '(none - placeholder may be wrong)'}")
    except Exception as exc:  # noqa: BLE001 - record verbatim, continue
        return f"DISCOVERY FAILED: {type(exc).__name__}: {exc}"


def build_live_config() -> CrossmatchConfig:
    base = CrossmatchConfig.load(CONFIG_EXAMPLE)
    cats: dict[str, CatalogConfig] = {}
    for key in base.required_catalogs:
        fc = base.catalogs[key]
        ls = LIVE_SETTINGS.get(key)
        if ls is None:
            cats[key] = fc
            continue
        live = LiveSettings(
            endpoint=ls["endpoint"], table=ls.get("table"), release=ls.get("release"),
            rate_limit_per_s=float(ls.get("rate", 1.0)),
            concurrency=int(ls.get("concurrency", 1)),
            timeout_s=TIMEOUT_S, max_attempts=MAX_ATTEMPTS, cache_ttl_s=3600.0,
            snapshot_max_age_h=float(ls.get("snapshot_max_age_h", 6.0)),
        )
        cats[key] = CatalogConfig(
            key=fc.key, display_name=fc.display_name, required=fc.required,
            point_source_radius_arcsec=fc.point_source_radius_arcsec,
            extended_radius_arcsec_max=fc.extended_radius_arcsec_max,
            q_over_n=fc.q_over_n, coverage_weight=fc.coverage_weight,
            dependency_group=fc.dependency_group, aggregator=fc.aggregator,
            aperture_min_arcsec=fc.aperture_min_arcsec,
            aperture_max_arcsec=fc.aperture_max_arcsec,
            ephemeris_sky_sigma_arcsec=fc.ephemeris_sky_sigma_arcsec,
            mode="live", live=live,
        )
    return CrossmatchConfig(
        schema_version=base.schema_version, config_path=base.config_path,
        fixture_dir=base.fixture_dir, required_catalogs=base.required_catalogs,
        catalogs=cats, hypothesis_priors=base.hypothesis_priors,
        known_hypotheses=base.known_hypotheses,
        dependency_groups=base.dependency_groups,
        systematic_floor_arcsec=base.systematic_floor_arcsec,
        epoch=base.epoch, coverage_utility_floor=base.coverage_utility_floor,
    )


def _match_summary(m) -> str:
    """First-match keys (parsed CatalogMatch shape)."""
    keys = [f"id={m.catalog_object_id}", f"ra={m.ra_deg:.5f}", f"dec={m.dec_deg:.5f}",
            f"morph={m.morphology.value}", f"mag={m.mag}", f"band={m.mag_band}",
            f"epoch={m.ref_epoch}", f"hyp={m.hypothesis.value if m.hypothesis else None}"]
    if m.extra:
        keys.append(f"extra_keys={sorted(m.extra.keys())[:12]}")
    return "; ".join(keys)


def query_catalog(adapter, key: str, ra: float, dec: float, radius: float,
                  epoch: float, designation: str = "") -> dict:
    pos = CandidatePosition(
        ra_deg=ra, dec_deg=dec,
        covariance=PositionCovariance.from_triplet([1e-6, 0.0, 1e-6]),
        epoch_mjd_tdb=epoch,
    )
    constraints = QueryConstraints(filters=(), max_results=None,
                                   candidate_id="liveval-3c273", designation=designation)
    t0 = time.time()
    try:
        res = adapter.query(pos, radius, epoch, constraints)
        return {
            "coverage_state": res.coverage_state.value,
            "n_matches": len(res.matches),
            "release": res.release,
            "first_match": _match_summary(res.matches[0]) if res.matches else "(none)",
            "error": res.error,
            "elapsed_s": round(time.time() - t0, 2),
        }
    except Exception as exc:  # noqa: BLE001 - record verbatim, continue (E1)
        return {"coverage_state": "EXCEPTION", "n_matches": 0, "release": "?",
                "first_match": "(none)", "error": f"{type(exc).__name__}: {exc}",
                "elapsed_s": round(time.time() - t0, 2)}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    epoch = now_mjd()
    log("=" * 78)
    log("CROSSMATCH LIVE-CATALOG FIRST-LIVE-RUN VALIDATION")
    log(f"run_utc: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    log(f"target: 3C 273  RA={TARGET_RA} Dec={TARGET_DEC}  (epoch MJD {epoch:.5f})")
    log(f"negative control: RA={NEG_RA} Dec={NEG_DEC}")
    log(f"MPC designation: {MPC_DESIGNATION!r}")
    log(f"config: {CONFIG_EXAMPLE}")
    log("=" * 78)

    cfg = build_live_config()
    adapters = build_adapters(cfg)
    log(f"built {len(adapters)} live adapters: {sorted(adapters)}\n")

    summary = {}
    for key in cfg.required_catalogs:
        adapter = adapters.get(key)
        if adapter is None:
            log(f"[{key}] NO ADAPTER BUILT"); continue
        ls = LIVE_SETTINGS[key]
        cc = cfg.catalogs[key]
        radius = cc.point_source_radius_arcsec
        log(f"--- {key} ({cc.display_name}) ---")
        log(f"  endpoint: {ls['endpoint']}")
        log(f"  configured table: {ls.get('table')}")
        disc = discover_tables(ls["endpoint"], ls.get("discover"))
        log(f"  TAP_SCHEMA discovery: {disc}")
        time.sleep(1.0 / max(ls.get("rate", 1.0), 0.001))  # parent 3.2 budget

        if key == "mpc":
            # MPC is single-object get-orb JSON, resolved by designation
            r = query_catalog(adapter, key, TARGET_RA, TARGET_DEC,
                              cc.aperture_min_arcsec, epoch, designation=MPC_DESIGNATION)
            log(f"  [3C273/Ceres] coverage={r['coverage_state']} matches={r['n_matches']} "
                f"elapsed={r['elapsed_s']}s")
            log(f"    first_match: {r['first_match']}")
            if r["error"]:
                log(f"    error: {r['error']}")
            summary[key] = {"endpoint": ls["endpoint"], "table": ls.get("table"),
                            "discovery": disc, "target": r}
            continue

        # position-based catalogs: target + negative control
        rt = query_catalog(adapter, key, TARGET_RA, TARGET_DEC, radius, epoch)
        log(f"  [3C273 r={radius}\"] coverage={rt['coverage_state']} matches={rt['n_matches']} "
            f"elapsed={rt['elapsed_s']}s")
        log(f"    first_match: {rt['first_match']}")
        if rt["error"]:
            log(f"    error: {rt['error']}")
        time.sleep(1.0 / max(ls.get("rate", 1.0), 0.001))
        rn = query_catalog(adapter, key, NEG_RA, NEG_DEC, radius, epoch)
        log(f"  [neg-control r={radius}\"] coverage={rn['coverage_state']} "
            f"matches={rn['n_matches']} elapsed={rn['elapsed_s']}s")
        if rn["error"]:
            log(f"    error: {rn['error']}")
        summary[key] = {"endpoint": ls["endpoint"], "table": ls.get("table"),
                        "discovery": disc, "radius_arcsec": radius,
                        "target": rt, "negative_control": rn}
        log("")

    log("=" * 78)
    log("SUMMARY (one line per catalog)")
    for key, s in summary.items():
        t = s["target"]
        log(f"  {key:10s} coverage={t['coverage_state']:24s} matches={t['n_matches']} "
            f"table={s.get('table')} err={'yes' if t.get('error') else 'no'}")
    log("=" * 78)
    log("NOTE: coverage_state reflects the adapter's real live response (or a")
    log("verbatim QUERY_FAILED/EXCEPTION). Required-column presence is implied by")
    log("a non-schema-drift state; a missing column surfaces as QUERY_FAILED.")

    OUT_FILE.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
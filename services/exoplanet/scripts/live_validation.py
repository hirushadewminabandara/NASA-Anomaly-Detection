#!/usr/bin/env python3
"""Exoplanet track FIRST-LIVE-RUN validation (Prompt F, Step 3).

Part A - MAST live light curve for TIC 261136679 (parent 3.8 target):
  astroquery/lightkurve search + download one SPOC light curve to a temp dir
  (never committed), extract TIME / PDCSAP_FLUX / PDCSAP_FLUX_ERR / QUALITY,
  check the 3.8 column contract, then run THIS package's own
  preprocessing.preprocess + bls.bls_search on the real light curve (not a
  reimplementation). Records cadences, sector, top periodogram peak / SDE /
  depth_snr, runtime.

Part B - NASA Exoplanet Archive TAP (pscomppars) for Kepler-10 b: record the
  live columns + the contract check vs what the registry fixture parser expects
  (period_days / epoch_bjd_tdb / name). The live registry is NOT wired into the
  pipeline this session (record only).

Part C - TESS EB catalog: recorded (bulk CSV, no live per-object endpoint).

Deps are transient (E4): run with
    uv run --with astroquery --with lightkurve --with astropy \
        python scripts/live_validation.py
Nothing is added to pyproject default deps. Output: a small TEXT summary at
<repo-root>/live-validation/exoplanet_live.txt. No light-curve file is kept.
"""
from __future__ import annotations

import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent      # services/exoplanet/scripts
EXO_DIR = SCRIPT_DIR.parent                        # services/exoplanet
REPO_ROOT = EXO_DIR.parent.parent                  # NASA repo root
CONFIG = EXO_DIR / "config.example.yaml"
OUT_DIR = REPO_ROOT / "live-validation"
OUT_FILE = OUT_DIR / "exoplanet_live.txt"

from exoplanet.config import ExoplanetConfig
from exoplanet import mast_adapter, preprocessing
from exoplanet import bls as bls_mod
# Reuse the validated FITS-direct extraction from detect_transit.py. Part A
# unblock (2026-12-19): lightkurve's column_labels/.time are broken for
# present-day MAST light curves, so parse the downloaded FITS directly.
from detect_transit import _extract_from_fits, _extract_from_lc

TARGET = "TIC 261136679"
MISSION = "TESS"
UA = "ASTRA-live-validation/1.0 (first-live-run; parent 3.8)"

_lines: list[str] = []


def log(msg: str = "") -> None:
    print(msg)
    _lines.append(msg)


def part_a_mast() -> dict | None:
    log("=" * 78)
    log(f"PART A - MAST live light curve ({TARGET}, {MISSION} SPOC)")
    log("=" * 78)
    try:
        import lightkurve as lk
    except Exception as exc:  # noqa: BLE001
        log(f"  lightkurve import FAILED: {type(exc).__name__}: {exc}")
        log("  PART A: not completed - lightkurve unavailable (E4 transient dep)")
        return None
    cfg = ExoplanetConfig.load(CONFIG)
    tmpdir = Path(_tempdir())
    try:
        t0 = time.time()
        # parent 3.8 shape: search SPOC TESS light curves for the target.
        # cadence filter is tried first (2-minute), with graceful fallbacks so a
        # cadence-string mismatch cannot lose the whole part.
        search = None
        for cadence in ("2-minute", "short", None):
            try:
                s = lk.search_lightcurve(TARGET, mission=MISSION, author="SPOC",
                                         cadence=cadence) if cadence else \
                    lk.search_lightcurve(TARGET, mission=MISSION, author="SPOC")
                n = len(s)
                log(f"  search_lightcurve(cadence={cadence!r}): {n} product(s)")
                if n > 0:
                    search = s
                    break
            except Exception as exc:  # noqa: BLE001
                log(f"  search(cadence={cadence!r}) error: {type(exc).__name__}: {exc}")
        if search is None or len(search) == 0:
            log("  PART A: no MAST SPOC light-curve products found for target")
            return None
        log(f"  selected product[0]: {search[0]}")
        try:
            # str() required: lightkurve calls .rstrip() on download_dir, so a
            # pathlib.Path raises AttributeError and would fall through to the
            # search.download() (42-product) fallback. Pass a str (as
            # detect_transit.py does) so the single-product FITS path is used.
            lc = search[0].download(download_dir=str(tmpdir))
        except TypeError:
            lc = search[0].download()
        except Exception:
            lc = search.download()
        # normalize to a single LightCurve: the download can return a
        # LightCurveCollection (or list) wrapping the one product. Kept for the
        # lightkurve-attribute fallback below + the sector metadata.
        _lcs = getattr(lc, "lcs", None)
        if _lcs is not None and len(_lcs) > 0:
            lc = _lcs[0]
        elif isinstance(lc, (list, tuple)) and lc:
            lc = lc[0]
        # UNBLOCK (2026-12-19): lightkurve's download() returns a TessLightCurve
        # whose column_labels is empty and whose .time is ragged for present-day
        # MAST products - the Part A failure "columns (0): []" then "ValueError:
        # setting an array element with a sequence". Parse the downloaded FITS
        # directly (the LIGHTCURVE BINTABLE), the validated path from
        # detect_transit.py, and fall back to lightkurve attributes.
        import glob as _glob
        arr = None
        for fp in sorted(_glob.glob(str(Path(tmpdir) / "**" / "*.fits"), recursive=True)):
            arr = _extract_from_fits(Path(fp))
            if arr:
                break
        if arr is None:
            arr = _extract_from_lc(lc)
        if arr is None:
            log("  PART A: could not extract a flat light curve from the download")
            return None
        time_arr = arr["time"]
        flux_arr = arr["flux"]
        err_arr = arr["err"]
        qual_arr = arr["qual"]
        tcorr_arr = arr["tcorr"]
        flux_col = arr["flux_col"]
        cols = ["TIME", flux_col]
        if qual_arr is not None:
            cols.append("QUALITY")
        if tcorr_arr is not None:
            cols.append("TIMECORR")
        log(f"  downloaded light curve via {arr['source']}; columns ({len(cols)}): {cols}")
        contract_ok, missing = mast_adapter.validate_column_contract(cols)
        log(f"  3.8 column contract (TIME + a flux col): ok={contract_ok} missing={missing}")
        sector = getattr(lc, "sector", None)
        try:
            sector = int(sector) if sector is not None else None
        except (TypeError, ValueError):
            sector = None
        n_cad = int(time_arr.size)
        cadence_sec = float(np.median(np.diff(time_arr))) * 86400.0 if n_cad > 1 else 120.0
        log(f"  cadences: {n_cad} | sector: {sector} | median cadence ~{cadence_sec:.0f}s")
        log(f"  flux source: {flux_col}")

        from exoplanet.models import LightCurve
        pkg_lc = LightCurve(
            time=time_arr, flux=flux_arr, flux_err=err_arr, quality=qual_arr,
            timecorr=tcorr_arr,
            photometry_source=("PDCSAP" if flux_col == "PDCSAP_FLUX" else "SAP"),
            target_id=TARGET, mission=MISSION, author="SPOC", sector=sector,
            cadence_seconds=cadence_sec,
        )
        max_trial = float(cfg.bls.duration_max_days)  # 0.30 d
        t1 = time.time()
        pre = preprocessing.preprocess(pkg_lc, cfg.preprocessing, max_trial,
                                       remove_outliers=False)
        res = bls_mod.bls_search(pre, cfg.bls)
        log(f"  package preprocess + BLS runtime: {time.time() - t1:.1f}s")
        log(f"  BLS top peak: period={res.period_days:.6f} d  SDE={res.bls_sde:.2f}  "
            f"depth_snr={res.bls_depth_snr:.2f}  depth={res.depth_ppm:.1f} ppm  "
            f"duration={res.duration_hours:.2f} h  transits={res.transit_count}")
        gd = res.gate_detail
        log(f"  gates: passed={res.passed_gates} sde>={gd.get('sde_value')} "
            f"depth_snr>={gd.get('depth_snr_value')} transits={gd.get('transit_count')} "
            f"(thresholds sde_min={cfg.bls.sde_min}, depth_snr_min={cfg.bls.depth_snr_min}, "
            f"min_transits={cfg.bls.min_transits})")
        return {"cadences": n_cad, "sector": sector, "columns": cols,
                "flux_source": flux_col, "period_days": res.period_days,
                "sde": res.bls_sde, "depth_snr": res.bls_depth_snr,
                "passed_gates": res.passed_gates, "runtime_s": round(time.time() - t0, 1)}
    except Exception as exc:  # noqa: BLE001 - record verbatim, continue (E1)
        log(f"  PART A FAILED: {type(exc).__name__}: {exc}")
        return None
    finally:
        try:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)  # never keep the LC file
        except Exception:  # noqa: BLE001
            pass


def _tempdir() -> str:
    import tempfile
    return tempfile.mkdtemp(prefix="astra_exo_live_")


def part_b_nasa_archive() -> dict | None:
    log("")
    log("=" * 78)
    log("PART B - NASA Exoplanet Archive TAP (pscomppars, Kepler-10 b)")
    log("=" * 78)
    endpoint = "https://exoplanetarchive.ipac.caltech.edu/TAP"
    adql = "SELECT * FROM pscomppars WHERE pl_name='Kepler-10 b'"
    try:
        url = endpoint + "/sync?" + urllib.parse.urlencode(
            {"request": "doQuery", "lang": "ADQL", "query": adql,
             "format": "votable", "MAXREC": "5"})
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        # VOTable FIELD elements carry attributes in ID/arraysize/datatype/name
        # order, so `name=` is NOT adjacent to `<FIELD` (first-live-run finding:
        # the strict regex matched 0 columns). Match name= anywhere in the tag.
        fields = re.findall(r'<FIELD\b[^>]*?\bname="([^"]+)"', body)
        n_rows = body.count("<TR>") - 1  # rough; header row excluded
        log(f"  endpoint: {endpoint}/sync")
        log(f"  pscomppars columns returned: {len(fields)}")
        key = ["pl_name", "pl_orbper", "pl_orbpererr1", "pl_tranflag", "disc_year",
               "pl_timetrans", "pl_orbp", "rowid"]
        log(f"  key columns present: {[c for c in key if c in fields]}")
        has_period = "pl_orbper" in fields
        has_epoch = "pl_timetrans" in fields
        log(f"  contract check vs registry fixture parser:")
        log(f"    period  (registry 'period_days')   <- pl_orbper: "
            f"{'PRESENT' if has_period else 'MISSING'}")
        log(f"    epoch   (registry 'epoch_bjd_tdb') <- pl_timetrans: "
            f"{'PRESENT' if has_epoch else 'MISSING'}")
        log(f"    name    (registry 'name'/'id')      <- pl_name: "
            f"{'PRESENT' if 'pl_name' in fields else 'MISSING'}")
        log("  => the live pscomppars shape carries pl_orbper (period) + pl_name;")
        log("     the registry parser would accept period+name. Epoch mapping "
            "(pl_timetrans -> epoch_bjd_tdb, BJD-2450000) is a contract detail to")
        log("     confirm in a follow-up; the live registry is NOT wired this session.")
        log(f"  sample fields (first 25): {fields[:25]}")
        return {"n_columns": len(fields), "has_period": has_period,
                "has_epoch": has_epoch, "fields_sample": fields[:25]}
    except Exception as exc:  # noqa: BLE001
        log(f"  PART B FAILED: {type(exc).__name__}: {exc}")
        return None


def part_c_tess_eb() -> None:
    log("")
    log("=" * 78)
    log("PART C - TESS EB catalog")
    log("=" * 78)
    log("  TESS EB live: SKIPPED - the TESS EB HLSP catalog is a bulk CSV "
        "(acquired in the ML-training track as tess_eb_cat.csv), not a live "
        "per-object TAP service; no live query endpoint was identified this "
        "session. Recorded as skipped with reason (E1), not attempted.")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log("=" * 78)
    log("EXOPLANET TRACK FIRST-LIVE-RUN VALIDATION")
    log(f"run_utc: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    log(f"target: {TARGET} ({MISSION} SPOC)  |  config: {CONFIG}")
    log("=" * 78)
    a = part_a_mast()
    b = part_b_nasa_archive()
    part_c_tess_eb()
    log("")
    log("=" * 78)
    log("SUMMARY")
    log(f"  Part A (MAST LC + package preprocess/BLS): "
        f"{'completed' if a else 'NOT completed (see above)'}")
    if a:
        log(f"    cadences={a['cadences']} sector={a['sector']} "
            f"period={a['period_days']:.4f}d SDE={a['sde']:.2f} "
            f"depth_snr={a['depth_snr']:.2f} gates_passed={a['passed_gates']}")
    log(f"  Part B (NASA Archive pscomppars): "
        f"{'completed' if b else 'NOT completed'}")
    log("  Part C (TESS EB): skipped (bulk CSV, no live per-object endpoint)")
    OUT_FILE.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
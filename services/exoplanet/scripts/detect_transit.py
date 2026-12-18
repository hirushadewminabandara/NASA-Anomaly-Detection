#!/usr/bin/env python
"""One-command transit detection for a single target.

Fetches a real MAST light curve (TESS / Kepler / K2), runs THIS package's
preprocess + BLS, and reports the top periodic-dip candidate together with the
vetting gates and a noise sanity check.

Usage (from services/exoplanet):
    uv run --with astroquery --with lightkurve --with astropy \
        python scripts/detect_transit.py "TIC 261136679"
    # filter a sector + save machine-readable output:
    uv run --with astroquery --with lightkurve --with astropy \
        python scripts/detect_transit.py "TIC 261136679" --sector 1 --json out.json

HONESTY (read before trusting any output):
- This FLAGS candidates. A gate-pass is a first-pass flag for human review,
  NOT a confirmed planet and NOT a discovery. Shallow / short-period signals
  are exactly where false positives live (stellar variability, systematics,
  background eclipsing binaries). Confirmation needs full vetting (odd/even
  depth, secondary eclipse, centroid motion, contamination) + follow-up
  observations. No software here confirms a discovery.
- Extraction note: lightkurve's download() currently returns a TessLightCurve
  whose .time is ragged and column_labels empty for present-day MAST products,
  so the downloaded FITS is parsed directly (the LIGHTCURVE BINTABLE). That is
  the validated path; a lightkurve-attribute fallback is kept for other cases.
"""
from __future__ import annotations

import argparse
import glob
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

# Make the package importable when run as a plain script (uv run or bare python).
_PKG_ROOT = Path(__file__).resolve().parents[1]
if str(_PKG_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_PKG_ROOT / "src"))

from exoplanet import bls as bls_mod  # noqa: E402
from exoplanet import mast_adapter  # noqa: E402
from exoplanet import preprocessing  # noqa: E402
from exoplanet.config import ExoplanetConfig  # noqa: E402
from exoplanet.models import LightCurve  # noqa: E402

CONFIG_PATH = _PKG_ROOT / "config.example.yaml"


def _flat(a) -> np.ndarray:
    return np.asarray(a, dtype=float).ravel()


def _extract_from_fits(fits_path: Path) -> dict | None:
    """Parse a SPOC light-curve FITS directly. Returns dict(time, flux, err,
    qual, tcorr, flux_col, source) or None if this file has no usable LC."""
    from astropy.io import fits

    with fits.open(fits_path) as hdul:
        for h in hdul:
            cols = getattr(h, "columns", None)
            if cols is None:
                continue
            cn = [c.name for c in cols]
            up = [c.upper() for c in cn]
            time_col = next((cn[up.index(c)] for c in ("TIME", "BTJD") if c in up), None)
            flux_col = next((cn[up.index(c)] for c in ("PDCSAP_FLUX", "SAP_FLUX") if c in up), None)
            if time_col is None or flux_col is None:
                continue
            t = _flat(h.data[time_col])
            f = _flat(h.data[flux_col])
            err_col = next((cn[up.index(c)] for c in (flux_col.upper() + "_ERR",) if c in up), None)
            e = _flat(h.data[err_col]) if err_col else np.ones_like(f)
            q = _flat(h.data["QUALITY"]) if "QUALITY" in up else None
            tc = _flat(h.data["TIMECORR"]) if "TIMECORR" in up else None
            good = np.isfinite(t) & np.isfinite(f) & np.isfinite(e)
            if int(good.sum()) < 50:
                continue
            return {
                "time": t[good], "flux": f[good], "err": e[good],
                "qual": (q[good] if q is not None else None),
                "tcorr": (tc[good] if tc is not None else None),
                "flux_col": flux_col, "source": f"fits:{fits_path.name}",
            }
    return None


def _extract_from_lc(lc) -> dict | None:
    """Fallback: pull flat arrays off a lightkurve LightCurve object."""
    flux = fc = None
    for attr in ("pdcsap_flux", "sap_flux", "flux"):
        try:
            a = _flat(getattr(lc, attr))
            if a.size and np.isfinite(a).sum() > 0.5 * a.size:
                flux, fc = a, attr.upper()
                break
        except Exception:
            pass
    if flux is None:
        return None
    t = None
    for g in (
        lambda: np.asarray(lc.time.value, dtype=float),
        lambda: np.asarray(lc.time, dtype=float),
        lambda: np.asarray(lc["TIME"], dtype=float),
    ):
        try:
            tt = _flat(g())
            if tt.size == flux.size and np.isfinite(tt).sum() > 0.5 * tt.size:
                t = tt
                break
        except Exception:
            pass
    if t is None:
        return None
    e = None
    for attr in ("pdcsap_flux_err", "sap_flux_err", "flux_err"):
        try:
            a = _flat(getattr(lc, attr))
            if a.size == flux.size:
                e = a
                break
        except Exception:
            pass
    if e is None:
        e = np.ones_like(flux)
    q = tc = None
    try:
        qq = _flat(lc.quality)
        if qq.size == flux.size:
            q = qq
    except Exception:
        pass
    try:
        cc = _flat(lc.timecorr)
        if cc.size == flux.size:
            tc = cc
    except Exception:
        pass
    return {"time": t, "flux": flux, "err": e, "qual": q, "tcorr": tc,
            "flux_col": fc, "source": "lightkurve-attrs"}


def fetch_lightcurve(target, mission, cadence, author, sector, tmpdir) -> dict:
    """Search MAST, download the first product, extract a flat light curve."""
    import lightkurve as lk

    search = lk.search_lightcurve(target, mission=mission, cadence=cadence,
                                  author=author, sector=sector)
    n_prod = len(search)
    if n_prod == 0:
        raise SystemExit(f"[detect] no {mission}/{author} light curves found for {target!r}")
    print(f"[detect] {n_prod} product(s) found; downloading the first ...")
    try:
        raw = search[0].download(download_dir=tmpdir)
    except TypeError:
        raw = search[0].download()

    for fp in sorted(glob.glob(str(Path(tmpdir) / "**" / "*.fits"), recursive=True)):
        arr = _extract_from_fits(Path(fp))
        if arr:
            return arr
    arr = _extract_from_lc(raw)
    if arr:
        return arr
    raise SystemExit("[detect] could not extract a flat light curve from the download")


def detect(target, mission="TESS", cadence="short", author="SPOC", sector=None,
           json_out=None, quiet=False) -> dict:
    cfg = ExoplanetConfig.load(CONFIG_PATH)
    tmpdir = tempfile.mkdtemp(prefix="detect_transit_")
    try:
        arr = fetch_lightcurve(target, mission, cadence, author, sector, tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    # Validate the extracted columns against the package's §3.8 contract.
    cols = ["TIME", arr["flux_col"]]
    if arr["qual"] is not None:
        cols.append("QUALITY")
    if arr["tcorr"] is not None:
        cols.append("TIMECORR")
    ok, missing = mast_adapter.validate_column_contract(cols)
    if not ok:
        raise SystemExit(f"[detect] column contract failed; missing={missing}")

    n = arr["time"].size
    cad = float(np.median(np.diff(arr["time"]))) * 86400.0 if n > 1 else 120.0
    pkg = LightCurve(
        time=arr["time"], flux=arr["flux"], flux_err=arr["err"],
        quality=arr["qual"], timecorr=arr["tcorr"],
        photometry_source=("PDCSAP" if arr["flux_col"] == "PDCSAP_FLUX" else "SAP"),
        target_id=target, mission=mission, author=author, sector=sector,
        cadence_seconds=cad,
    )
    max_trial = float(cfg.bls.duration_max_days)
    pre = preprocessing.preprocess(pkg, cfg.preprocessing, max_trial, remove_outliers=False)
    res = bls_mod.bls_search(pre, cfg.bls)

    noise_ppm = float(np.std(pre.flux)) * 1e6
    mederr_ppm = float(np.median(pre.flux_err)) * 1e6
    candidate = bool(res.passed_gates)

    result = {
        "target": target, "mission": mission, "author": author, "sector": sector,
        "n_points": n, "cadence_seconds": round(cad, 1),
        "flux_column": arr["flux_col"], "extraction": arr["source"],
        "column_contract_ok": ok,
        "noise_ppm_per_point": round(noise_ppm, 1),
        "median_flux_err_ppm": round(mederr_ppm, 1),
        "period_days": res.period_days, "depth_ppm": res.depth_ppm,
        "duration_hours": res.duration_hours, "transit_count": res.transit_count,
        "bls_sde": res.bls_sde, "bls_depth_snr": res.bls_depth_snr,
        "gates_passed": res.passed_gates, "gate_detail": res.gate_detail,
        "candidate": candidate,
        "verdict": ("first-pass candidate (gates passed); NOT a confirmed planet"
                    if candidate else "no detection above vetting thresholds"),
        "caveat": ("A gate-pass is a flag for human review, not a discovery. Confirm "
                   "with full vetting (odd/even, secondary, centroid, contamination) "
                   "+ follow-up observations."),
    }

    if not quiet:
        print(f"[detect] n={n} cadence~{cad:.0f}s flux={arr['flux_col']} "
              f"extraction={arr['source']}")
        print(f"[detect] noise~{noise_ppm:.0f} ppm/pt (median err {mederr_ppm:.0f} ppm)")
        print(f"[detect] period={res.period_days:.6f} d  depth={res.depth_ppm:.1f} ppm  "
              f"duration={res.duration_hours:.2f} h  transits={res.transit_count}")
        print(f"[detect] SDE={res.bls_sde:.2f}  depth_snr={res.bls_depth_snr:.2f}  "
              f"gates_passed={res.passed_gates}")
        print(f"[detect] verdict: {result['verdict']}")
        print(f"[detect] caveat: {result['caveat']}")
    if json_out:
        Path(json_out).write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        if not quiet:
            print(f"[detect] wrote {json_out}")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(
        description="One-command transit detection. Flags candidates; does NOT confirm discoveries.")
    ap.add_argument("target", help="target id or name, e.g. 'TIC 261136679'")
    ap.add_argument("--mission", default="TESS", choices=["TESS", "KEPLER", "K2"])
    ap.add_argument("--cadence", default="short", help="'short' (2-min) or 'long' (30-min)")
    ap.add_argument("--author", default="SPOC")
    ap.add_argument("--sector", type=int, default=None, help="restrict to one sector")
    ap.add_argument("--json", dest="json_out", default=None, help="write the result JSON here")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    detect(args.target, args.mission, args.cadence, args.author, args.sector,
           args.json_out, args.quiet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
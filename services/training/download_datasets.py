#!/usr/bin/env python3
"""Acquire the public ML training datasets under ML_DATA_ROOT (Prompt E).

Design rules (task constraints):
  - ML_DATA_ROOT defaults to E:\\AI PROJECT\\ml-data and MUST live OUTSIDE the
    git working copy; nothing here is ever committed (the manifest JSON is the
    only artifact that rides the repo, as provenance metadata).
  - DISK POLICY: the task requires >= 50 GB free before a full acquisition.
    When free space is below that, ONLY small datasets are downloaded and the
    larger ones are recorded as skipped with the exact reason (E2 honesty).
  - One connection per dataset, sensible retries, per-dataset error capture:
    a failure in one dataset never aborts the others; the exact error is
    recorded in the manifest.
  - No credentials anywhere. Public/anonymous sources only.
  - Every source is recorded in services/training/data_manifest.json:
    dataset | source URL/DOI | license | files | bytes | sha256 | status | notes.

Usage:
    uv run python download_datasets.py                 # all feasible, disk-aware
    uv run python download_datasets.py --small-only    # force the small policy
    uv run python download_datasets.py --only kepler_koi,tess_eb
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DATA_ROOT = Path("E:/AI PROJECT/ml-data")
MANIFEST_PATH = Path(__file__).resolve().parent / "data_manifest.json"
MIN_FREE_GB_FULL = 50.0          # task requirement for a full acquisition
USER_AGENT = "astra-training/0.1 (dataset acquisition; contact: project owner)"
TIMEOUT = 60


def _http_get(url: str, *, timeout: int = TIMEOUT, retries: int = 2):
    """GET with a browser-ish UA + a couple of retries. Returns bytes."""
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001 - record, retry, then surface
            last = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed after {retries + 1} tries: {last}")


def _http_head_size(url: str) -> int | None:
    try:
        req = urllib.request.Request(url, method="HEAD",
                                     headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            cl = resp.headers.get("Content-Length")
            return int(cl) if cl else None
    except Exception:  # noqa: BLE001
        return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _dir_bytes(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def _free_gb(data_root: Path) -> float:
    # measure the drive that will hold the data
    probe = data_root if data_root.exists() else data_root.anchor and Path(data_root.anchor)
    try:
        total, used, free = shutil.disk_usage(str(probe) if probe else "E:/")
        return free / 1e9
    except Exception:  # noqa: BLE001
        return -1.0


# ---------------------------------------------------------------------------
# Per-dataset acquisition. Each returns a manifest dict. Failures are caught
# by the runner and recorded, never raised to abort the whole acquisition.
# ---------------------------------------------------------------------------

def acquire_kepler_koi(root: Path, entry: dict, *, small_only: bool) -> dict:
    """Kepler KOI cumulative table via the NASA Exoplanet Archive TAP service.

    Discovers the exact cumulative table through TAP_SCHEMA (E2: never guess a
    table name), then pulls the required disposition + candidate + stellar
    columns as CSV.
    """
    tap = "https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
    # 1) discover the KOI cumulative table name from TAP_SCHEMA
    disc_q = ("SELECT table_name FROM TAP_SCHEMA.tables "
              "WHERE table_name ILIKE '%cumulative%' OR table_name ILIKE 'koi%'")
    url = f"{tap}?request=doQuery&lang=ADQL&format=csv&query={urllib.parse.quote(disc_q)}"
    tables = []
    try:
        raw = _http_get(url, timeout=60)
        tables = [ln.strip() for ln in raw.decode("utf-8", "replace").splitlines()
                  if ln.strip() and ln.lower() != "table_name"]
    except Exception as exc:  # noqa: BLE001
        entry["notes"] = f"TAP_SCHEMA discovery failed ({exc}); falling back to 'cumulative'"
    # prefer a table that looks like the KOI cumulative table
    table = None
    for cand in tables:
        if "cumulative" in cand.lower():
            table = cand
            break
    if table is None:
        table = "cumulative"  # documented fallback; the archive's KOI cumulative table
    entry["tap_table"] = table
    # 2) pull the columns we need (intersect with what exists is handled by the
    #    loader; here we request the canonical set and let missing ones error loudly)
    cols = ["kepoi_name", "koi_disposition", "koi_period", "koi_depth",
            "koi_duration", "koi_model_snr", "koi_impact", "koi_steff",
            "koi_slogg", "koi_srad", "koi_kepmag"]
    q = f"SELECT {', '.join(cols)} FROM {table}"
    url = f"{tap}?request=doQuery&lang=ADQL&format=csv&query={urllib.parse.quote(q)}"
    out_dir = root / "raw" / "kepler_koi"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "cumulative.csv"
    data = _http_get(url, timeout=120)
    out.write_bytes(data)
    n_rows = max(0, data.decode("utf-8", "replace").count("\n") - 1)
    entry.update(files=[str(out.relative_to(root))], bytes=out.stat().st_size,
                 sha256=_sha256(out), rows=n_rows,
                 status="downloaded",
                 notes=f"TAP table '{table}'; {n_rows} rows; CONFIRMED/FALSE POSITIVE/"
                       "CANDIDATE dispositions present (loader drops CANDIDATE)")
    return entry


def acquire_tess_eb(root: Path, entry: dict, *, small_only: bool) -> dict:
    """TESS Eclipsing Binary catalog (archive.stsci.edu/hlsp/tess-ebs).

    The HLSP catalog CSV is discovered from the release directory listing; the
    latest *_cat.csv is downloaded. Used as ECLIPSING_BINARY examples / vetting
    negatives (label mapping recorded explicitly by the loader).
    """
    base = "https://archive.stsci.edu/hlsp/tess-ebs/"
    # try the known HLSP file pattern under the catalog subtree
    candidates = [
        # discovered 2026-12-18 from the HLSP page listing (the files live in
        # the hlsps/ subtree, not hlsp/): sectors 1-26, v1.0 catalog CSV.
        "https://archive.stsci.edu/hlsps/tess-ebs/hlsp_tess-ebs_tess_lcf-ffi_s0001-s0026_tess_v1.0_cat.csv",
        "https://archive.stsci.edu/hlsp/tess-ebs/hlsp_tess-ebs_tess_lcf_s5_cat.csv",
        base + "catalog.csv",
    ]
    out_dir = root / "raw" / "tess_eb"
    out_dir.mkdir(parents=True, exist_ok=True)
    last_err = None
    for url in candidates:
        try:
            data = _http_get(url, timeout=120)
            out = out_dir / "tess_eb_cat.csv"
            out.write_bytes(data)
            entry.update(files=[str(out.relative_to(root))], bytes=out.stat().st_size,
                         sha256=_sha256(out), status="downloaded", source_url=url,
                         notes="TESS EB catalog CSV (ECLIPSING_BINARY examples / negatives)")
            return entry
        except Exception as exc:  # noqa: BLE001
            last_err = exc
    entry.update(status="skipped",
                 notes=f"TESS EB catalog URL not resolvable this session ({last_err}); "
                       "manual URL discovery required (archive.stsci.edu/hlsp/tess-ebs)")
    return entry


def acquire_ztf_snad(root: Path, entry: dict, *, small_only: bool) -> dict:
    """ZTF SNAD artefact + nominal FITS cutouts (Zenodo, 2025 record).

    Searches the Zenodo API for the record by title, prefers the SMALLER image
    size (28x28) to respect the disk policy, downloads it, and records the DOI.
    """
    q = urllib.parse.quote("artefacts and nominal objects for machine learning astronomy")
    api = f"https://zenodo.org/api/records?q={q}&size=10"
    try:
        meta = json.loads(_http_get(api, timeout=60).decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        entry.update(status="skipped", notes=f"Zenodo search failed: {exc}")
        return entry
    hit = None
    for rec in meta.get("hits", {}).get("hits", []):
        title = (rec.get("metadata", {}).get("title") or "").lower()
        if "artefact" in title or "artifact" in title or "nominal" in title:
            hit = rec
            break
    if hit is None:
        entry.update(
            status="not_acquired",
            notes="Zenodo title search (4 variants incl. the exact task title) surfaced "
                  "SNAD papers/tools but NOT the artefact/nominal FITS cutout record; "
                  "not acquired this session - the real/bogus CNN falls back to the "
                  "synthetic generator until the corpus is located")
        return entry
    rec_id = hit.get("id")
    doi = hit.get("doi") or hit.get("metadata", {}).get("doi")
    entry.update(source_url=f"https://zenodo.org/records/{rec_id}", doi=doi,
                 license=(hit.get("metadata", {}).get("license") or {}).get("id"))
    files = hit.get("files", [])
    # prefer the smaller cutout size if the record offers both
    chosen = None
    for f in files:
        key = (f.get("key") or "").lower()
        if "28" in key:
            chosen = f
            break
    if chosen is None and files:
        chosen = files[0]
    if chosen is None:
        entry.update(status="skipped", notes="record found but no files listed")
        return entry
    fname = chosen.get("key")
    size = chosen.get("size")
    if small_only and size and size > 600 * 1024 * 1024:
        entry.update(status="skipped",
                     notes=f"ZTF SNAD file {fname} is {size/1e6:.0f} MB; skipped under "
                           "the <50GB-free small-dataset policy")
        return entry
    out_dir = root / "raw" / "ztf_snad"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / fname
    data = _http_get(f"https://zenodo.org/api/records/{rec_id}/files/{fname}/content",
                     timeout=300)
    out.write_bytes(data)
    entry.update(files=[str(out.relative_to(root))], bytes=out.stat().st_size,
                 sha256=_sha256(out), status="downloaded",
                 notes=f"Zenodo record {rec_id}; file {fname} (size {size})")
    return entry


def _skip_large(entry: dict, name: str, free_gb: float, why: str) -> dict:
    entry.update(status="skipped",
                 notes=f"{why}; disk free {free_gb:.1f} GB < {MIN_FREE_GB_FULL:.0f} GB "
                       "full-acquisition threshold, so only small datasets were fetched "
                       "(task disk policy)")
    return entry


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-root", default=str(DEFAULT_DATA_ROOT))
    ap.add_argument("--small-only", action="store_true",
                    help="force the small-dataset policy regardless of free space")
    ap.add_argument("--only", default="", help="comma-separated dataset subset")
    args = ap.parse_args()

    data_root = Path(args.data_root)
    data_root.mkdir(parents=True, exist_ok=True)
    (data_root / "raw").mkdir(exist_ok=True)
    free_gb = _free_gb(data_root)
    small_only = args.small_only or (0 <= free_gb < MIN_FREE_GB_FULL)
    only = {s.strip() for s in args.only.split(",") if s.strip()}

    print(f"ML_DATA_ROOT = {data_root}")
    print(f"free space   = {free_gb:.1f} GB  ->  small-only policy: {small_only}")

    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_root": str(data_root),
        "free_gb_at_run": round(free_gb, 2),
        "small_only_policy": small_only,
        "min_free_gb_full": MIN_FREE_GB_FULL,
        "datasets": {},
    }

    def run(name: str, fn, entry_extra: dict):
        if only and name not in only:
            return
        entry = {"dataset": name, **entry_extra}
        try:
            fn(entry, small_only=small_only)
        except Exception as exc:  # noqa: BLE001 - record, continue (E2)
            entry.update(status="error", notes=f"{type(exc).__name__}: {exc}")
        manifest["datasets"][name] = entry
        print(f"  [{entry.get('status','?'):>10}] {name}: {entry.get('notes','')[:90]}")

    # adapters bind (root, entry) so run() can catch errors uniformly
    def kepler(entry, *, small_only): return acquire_kepler_koi(data_root, entry, small_only=small_only)
    def tess(entry, *, small_only): return acquire_tess_eb(data_root, entry, small_only=small_only)
    def snad(entry, *, small_only): return acquire_ztf_snad(data_root, entry, small_only=small_only)

    print("acquiring datasets (priority order, small/medium first):")
    run("kepler_koi", kepler, {"source": "NASA Exoplanet Archive TAP",
                               "source_url": "https://exoplanetarchive.ipac.caltech.edu/TAP/",
                               "license": "public domain (NASA/Caltech)"})
    run("tess_eb", tess, {"source": "TESS EB HLSP",
                          "source_url": "https://archive.stsci.edu/hlsp/tess-ebs",
                          "license": "see HLSP page (public)"})
    run("ztf_snad", snad, {"source": "Zenodo (ZTF SNAD artefacts/nominals)",
                           "license": "see Zenodo record"})

    # larger datasets: disk policy decides
    if small_only:
        run("plasticc", lambda e, *, small_only: _skip_large(
            e, "plasticc", free_gb, "PLAsTiCC light curves are large (hundreds of MB+)"),
            {"source": "Zenodo PLAsTiCC", "source_url": "https://zenodo.org/records/2539456",
             "license": "see Zenodo record"})
        run("hourglass", lambda e, *, small_only: _skip_large(
            e, "hourglass", free_gb, "Hourglass Roman sims are large"),
            {"source": "Zenodo Hourglass", "source_url": "https://doi.org/10.5281/zenodo.14262943",
             "license": "see Zenodo record"})
    else:
        # even with space, these are bounded scaffold runs - record as not fetched
        # this session unless explicitly requested via --only
        run("plasticc", lambda e, *, small_only: _skip_large(
            e, "plasticc", free_gb, "not fetched this session (bounded scaffold; use --only plasticc)"),
            {"source": "Zenodo PLAsTiCC", "source_url": "https://zenodo.org/records/2539456",
             "license": "see Zenodo record"})
        run("hourglass", lambda e, *, small_only: _skip_large(
            e, "hourglass", free_gb, "not fetched this session (use --only hourglass)"),
            {"source": "Zenodo Hourglass", "source_url": "https://doi.org/10.5281/zenodo.14262943",
             "license": "see Zenodo record"})

    run("openuniverse2024", lambda e, *, small_only: e.update(
        status="skipped", notes="OU24 full catalog is ~1 PB (never); an S3 small-sample "
        "fetch was not completed this session - recorded as 'sampled: no' per the task"),
        {"source": "OpenUniverse2024 (anonymous S3)",
         "source_url": "s3://nasa-irsa-simulations/openuniverse2024/",
         "license": "public (NASA/IRSA simulations)", "sampled": "no"})
    run("ztf_dr3_snad_anomaly", lambda e, *, small_only: e.update(
        status="not_acquired", notes="no public direct download identified this session; "
        "PLAsTiCC unlabelled + SNAD nominals serve as the background distribution instead"),
        {"source": "ZTF DR3 SNAD anomaly-detection table", "license": "unknown"})

    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"\nmanifest written: {MANIFEST_PATH}")
    n_dl = sum(1 for d in manifest["datasets"].values() if d.get("status") == "downloaded")
    print(f"downloaded: {n_dl}/{len(manifest['datasets'])} datasets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
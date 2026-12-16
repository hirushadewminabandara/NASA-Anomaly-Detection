"""Deterministic synthetic FITS cutout products (Phase 2 FITS bridge, Option A).

Per PHASE2_FITS_BRIDGE_SCOPE.md Option A and its resolved defaults:

- Q1 header contract: synthetic Roman-WFI-like keys (TAN WCS, MJD-TDB,
  EXPTIME, FILTER, BANDPASS, SATURATE, PSFSIGMA, NOISEADU) versioned via
  the ``HDRVER`` keyword (FITS keywords are limited to 8 characters, so the
  scope note's ``ASTRA-HDR-VER`` example is realized as ``HDRVER``); real
  Roman headers migrate later.
- Q2 size budget: <= 128x128 float32 per cutout; committed fixtures stay
  under the 1 MB total budget; ``scripts/regenerate_cutouts.py`` keeps them
  reproducible.
- Q3 location: the caller passes the cutout directory (adapter-owned;
  committed fixtures live under ``tests/fixtures/cutouts/``).
- Q4 provenance: science + reference only - the adapter never emits a
  DIFFERENCE product; diffextract computes the difference (parent §3.4).

Determinism: the same alert yields byte-identical FITS across runs (seeded
PCG64 streams derived from source_product_id + native_detection_id; no
wall-clock keywords are written).

Header keywords consumed by diffextract's ``fixture_images.load_exposure``
(unmodified): NOISEADU (required, variance = NOISEADU^2), MJD-TDB
(required), EXPTIME, SURVEY, FILTER, BANDPASS, SATURATE, PSFSIGMA
(optional), plus a TAN RA/Dec WCS satisfying ``validate_wcs``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from astropy.io import fits

from rapid_replay_adapter.models import SyntheticAlert

CUTOUT_HEADER_VERSION = "astra-cutout-v1"
CUTOUT_MEDIA_TYPE = "application/fits"

# Scaffold constants - grounded in the diffextract config, documented here,
# never presented as measured instrument values:
NOISEADU_ADUI = 10.0  # noise level; load_exposure builds variance = NOISEADU^2
SATURATE_ADUI = 60000.0  # matches diffextract quality.saturation_level_adu
PSFSIGMA_PIX = 2.0  # matches diffextract psf.science_sigma_pix
SOURCE_AMPLITUDE_ADUI = 200.0  # injected source peak (SNR ~20/pixel vs noise)
SOURCE_SIGMA_PIX = 2.0
CRVAL1_DEG = 150.0
CRVAL2_DEG = 2.0
CDELT_DEG = 0.0002777777778  # 1.0 arcsec/pixel
GOLDEN = 0x9E3779B97F4A7C15  # stream-separation constant (uint64)
UINT64_MASK = 0xFFFFFFFFFFFFFFFF

# Header keywords carried into the manifest for bridge/tests (all <= 8 chars).
MANIFEST_HEADER_KEYS = (
    "NOISEADU",
    "MJD-TDB",
    "EXPTIME",
    "SURVEY",
    "FILTER",
    "BANDPASS",
    "SATURATE",
    "PSFSIGMA",
    "HDRVER",
)


class CutoutError(RuntimeError):
    """Base typed error for cutout production."""


@dataclass(frozen=True)
class CutoutProduct:
    """One produced FITS cutout, referenced (not carried) by the manifest."""

    kind: str  # CUTOUT_SCIENCE | CUTOUT_REFERENCE
    path: Path
    uri: str
    version_id: str
    sha256: str
    shape: list[int]
    header: dict[str, Any]


def _seed_for(alert: SyntheticAlert) -> int:
    material = f"{alert.source_product_id}|{alert.native_detection_id}"
    return int.from_bytes(hashlib.sha256(material.encode("utf-8")).digest()[:8], "big")


def _build_header(alert: SyntheticAlert, *, kind: str, shape: int) -> fits.Header:
    hdr = fits.Header()
    hdr["CTYPE1"] = ("RA---TAN", "tan projection (diffextract VALID_CTYPES)")
    hdr["CTYPE2"] = ("DEC--TAN", "tan projection (diffextract VALID_CTYPES)")
    hdr["CRVAL1"] = (CRVAL1_DEG, "right ascension at CRPIX (deg, ICRS)")
    hdr["CRVAL2"] = (CRVAL2_DEG, "declination at CRPIX (deg, ICRS)")
    hdr["CDELT1"] = (CDELT_DEG, "pixel scale (deg/pix)")
    hdr["CDELT2"] = (CDELT_DEG, "pixel scale (deg/pix)")
    hdr["CRPIX1"] = ((shape + 1) / 2.0, "reference pixel (1-based centre)")
    hdr["CRPIX2"] = ((shape + 1) / 2.0, "reference pixel (1-based centre)")
    hdr["NOISEADU"] = (NOISEADU_ADUI, "noise level (ADU); variance = NOISEADU^2")
    hdr["MJD-TDB"] = (
        alert.observation.mjd_mid,
        "exposure midpoint epoch (MJD, TDB), verbatim from the packet",
    )
    hdr["EXPTIME"] = (
        (alert.observation.mjd_end - alert.observation.mjd_start) * 86400.0,
        "exposure time (s), derived from the packet MJD span",
    )
    hdr["SURVEY"] = (alert.observation.survey, "survey, verbatim from the packet observation")
    hdr["FILTER"] = (alert.observation.filter_id, "filter id, verbatim from the packet")
    hdr["BANDPASS"] = (
        alert.observation.bandpass_version,
        "bandpass version, verbatim from the packet",
    )
    hdr["SATURATE"] = (SATURATE_ADUI, "saturation level (ADU)")
    hdr["PSFSIGMA"] = (PSFSIGMA_PIX, "PSF sigma (pixels)")
    hdr["HDRVER"] = (CUTOUT_HEADER_VERSION, "synthetic cutout header contract version")
    hdr["SPID"] = (alert.source_product_id, "source product id (provenance)")
    hdr["NID"] = (alert.native_detection_id, "native detection id (provenance)")
    hdr["CKIN"] = (kind, "cutout kind (provenance)")
    return hdr


def _science_plane(rng: np.random.Generator, shape: int) -> np.ndarray:
    """Seeded noise + one injected Gaussian source (detection-friendly)."""
    noise = rng.normal(0.0, NOISEADU_ADUI, size=(shape, shape))
    yy, xx = np.mgrid[0:shape, 0:shape]
    px = float(rng.integers(shape // 4, 3 * shape // 4))
    py = float(rng.integers(shape // 4, 3 * shape // 4))
    r2 = (xx - px) ** 2 + (yy - py) ** 2
    source = SOURCE_AMPLITUDE_ADUI * np.exp(-r2 / (2.0 * SOURCE_SIGMA_PIX**2))
    return (noise + source).astype(np.float32)


def _reference_plane(rng: np.random.Generator, shape: int) -> np.ndarray:
    """Seeded noise only (deep-template stand-in; no source)."""
    return rng.normal(0.0, NOISEADU_ADUI, size=(shape, shape)).astype(np.float32)


def generate_cutouts_for_alert(
    alert: SyntheticAlert,
    cutout_dir: Path | str,
    *,
    shape: int = 128,
) -> list[CutoutProduct]:
    """Produce the science + reference FITS cutouts for one validated alert.

    Deterministic: the same alert and shape yield byte-identical files.
    Raises :class:`CutoutError` on an out-of-budget shape or a write failure
    (never silently skips - E2 discipline).
    """
    if not 32 <= shape <= 128:
        raise CutoutError(f"cutout shape {shape} outside the Q2 budget (32..128 pixels)")
    cutout_dir = Path(cutout_dir)
    seed = _seed_for(alert)
    streams = (
        ("CUTOUT_SCIENCE", "science", _science_plane(np.random.default_rng(seed), shape)),
        (
            "CUTOUT_REFERENCE",
            "reference",
            _reference_plane(np.random.default_rng((seed + GOLDEN) & UINT64_MASK), shape),
        ),
    )
    products: list[CutoutProduct] = []
    try:
        cutout_dir.mkdir(parents=True, exist_ok=True)
        for kind, suffix, plane in streams:
            hdr = _build_header(alert, kind=kind, shape=shape)
            path = cutout_dir / f"{alert.source_product_id}_{suffix}.fits"
            fits.PrimaryHDU(data=plane, header=hdr).writeto(path, overwrite=True)
            raw = path.read_bytes()
            products.append(
                CutoutProduct(
                    kind=kind,
                    path=path,
                    uri=path.as_uri(),
                    version_id=CUTOUT_HEADER_VERSION,
                    sha256=hashlib.sha256(raw).hexdigest(),
                    shape=[shape, shape],
                    header={key: hdr[key] for key in MANIFEST_HEADER_KEYS},
                )
            )
    except OSError as exc:
        raise CutoutError(f"cutout write failed for {alert.source_product_id}: {exc}") from exc
    return products


def build_manifest_entry(
    alert: SyntheticAlert,
    products: list[CutoutProduct],
    *,
    triggering_detection_id: str,
) -> dict[str, Any]:
    """One manifest entry: the alert identity + its referenced cutouts."""
    return {
        "triggering_detection_id": triggering_detection_id,
        "source_product_id": alert.source_product_id,
        "native_detection_id": alert.native_detection_id,
        "header_version": CUTOUT_HEADER_VERSION,
        "cutouts": [
            {
                "kind": product.kind,
                "uri": product.uri,
                "version_id": product.version_id,
                "sha256": product.sha256,
                "media_type": CUTOUT_MEDIA_TYPE,
                "shape": product.shape,
                "header": product.header,
            }
            for product in products
        ],
    }


def write_cutout_manifest(path: Path | str, entries: list[dict[str, Any]]) -> None:
    """Merge-write the manifest keyed by triggering_detection_id.

    Resume-safe: entries from a previous run are kept unless this run
    replaces them; the file is written sorted and deterministic.
    """
    path = Path(path)
    existing: dict[str, dict[str, Any]] = {}
    if path.is_file():
        for entry in json.loads(path.read_text(encoding="utf-8")):
            existing[entry["triggering_detection_id"]] = entry
    for entry in entries:
        existing[entry["triggering_detection_id"]] = entry
    ordered = [existing[key] for key in sorted(existing)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ordered, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_cutout_manifest(path: Path | str) -> list[dict[str, Any]]:
    """Read the manifest (empty list when absent - the clean/empty path)."""
    path = Path(path)
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise CutoutError(f"manifest must be a JSON array: {path}")
    return data

"""Load FITS fixtures into typed ExposureInput objects.

Variance handling (documented approximation): fixture products carry a
uniform effective variance = NOISEADU^2 from the header - the
"effective covariance approximation" section 3.5 point 2 allows; real
products carry resampled pixel covariance.

WCS: built from the header, then structurally validated. An invalid WCS
(e.g. the bad_wcs.fits fixture, CDELT=0) yields ``wcs=None`` plus the
reason in ``wcs_error`` so the engine can reject the region (R2) - it
never crashes the loader.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from astropy.io import fits

from diffextract.models import ExposureInput
from diffextract.wcs_registration import build_wcs, validate_wcs


class AdapterError(ValueError):
    """Base typed error for the fixture adapters."""


class FixtureNotFound(AdapterError):
    """Raised when a fixture path does not exist."""


class FixtureInvalidError(AdapterError):
    """Raised when a fixture exists but is malformed or unreadable."""


def load_exposure(path: str | Path, *, exposure_id: str | None = None) -> ExposureInput:
    """Read one FITS fixture into an ExposureInput.

    Required header keywords: NOISEADU (variance), MJD-TDB (epoch).
    Optional: EXPTIME (default 1.0), SURVEY, FILTER, BANDPASS, SATURATE
    (-> saturation_level_adu), PSFSIGMA (-> psf_sigma_pix).
    """
    path = Path(path)
    if not path.exists():
        raise FixtureNotFound(f"fixture not found: {path}")
    try:
        with fits.open(path) as hdul:
            data = np.asarray(hdul[0].data, dtype=float)
            header = hdul[0].header
    except Exception as exc:
        raise FixtureInvalidError(f"{path}: cannot read FITS: {exc}") from exc
    if data.ndim != 2:
        raise FixtureInvalidError(f"{path}: expected a 2D image, got shape {data.shape}")

    wcs, wcs_error = None, None
    try:
        candidate = build_wcs(header)
        valid, reason = validate_wcs(candidate)
        if valid:
            wcs = candidate
        else:
            wcs_error = reason
    except Exception as exc:
        wcs_error = f"WCS build failed: {exc}"

    if "NOISEADU" not in header:
        raise FixtureInvalidError(f"{path}: missing NOISEADU header keyword (variance plane)")
    noise = float(header["NOISEADU"])
    if not np.isfinite(noise) or noise <= 0.0:
        raise FixtureInvalidError(f"{path}: NOISEADU must be a positive finite number")
    variance = np.full(data.shape, noise ** 2, dtype=float)

    if "MJD-TDB" not in header:
        raise FixtureInvalidError(f"{path}: missing MJD-TDB header keyword (epoch)")
    mjd = float(header["MJD-TDB"])

    saturation = float(header["SATURATE"]) if "SATURATE" in header else None
    psf_sigma = float(header["PSFSIGMA"]) if "PSFSIGMA" in header else None

    return ExposureInput(
        exposure_id=exposure_id or path.stem,
        data=data,
        variance=variance,
        wcs=wcs,
        wcs_error=wcs_error,
        mjd_tdb=mjd,
        exptime=float(header.get("EXPTIME", 1.0)),
        filter_id=str(header.get("FILTER", "")),
        bandpass_version=str(header.get("BANDPASS", "")),
        survey=str(header.get("SURVEY", "")),
        saturation_level_adu=saturation,
        psf_sigma_pix=psf_sigma,
        mask=None,
    )


def load_reference_stack(directory: str | Path, *, pattern: str = "*.fits") -> list[ExposureInput]:
    """Load every FITS in ``directory`` (sorted by filename) as a stack."""
    directory = Path(directory)
    if not directory.is_dir():
        raise FixtureNotFound(f"stack directory not found: {directory}")
    paths = sorted(directory.glob(pattern))
    if not paths:
        raise FixtureNotFound(f"no FITS files matching {pattern!r} in {directory}")
    return [load_exposure(p) for p in paths]

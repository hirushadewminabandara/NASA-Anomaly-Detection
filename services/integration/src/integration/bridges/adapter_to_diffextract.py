"""Bridge: adapter cutout products -> diffextract ExposureInputs (step 0).

Consumes the rapid_replay_adapter's cutout manifest (the companion JSON
written next to the FITS products - PHASE2_FITS_BRIDGE_SCOPE.md Option A,
resolved defaults Q1-Q4) and yields diffextract ExposureInputs via
diffextract's OWN ``fixture_images`` loader. diffextract is NOT modified:
the adapter conforms to ``load_exposure``'s header contract (NOISEADU,
MJD-TDB, EXPTIME, SURVEY, FILTER, BANDPASS, SATURATE, PSFSIGMA + a TAN
WCS that satisfies ``validate_wcs``).

Integrity: every cutout file's sha256 is verified against the manifest
before loading (E2 discipline: fail loudly, never load unverified bytes).
The manifest references products by ``file://`` URI; the adapter never
carries pixels in the Avro envelope (parent section 4.1).
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from diffextract.adapters import fixture_images
from diffextract.models import ExposureInput


class BridgeError(RuntimeError):
    """Typed error for adapter->diffextract bridge failures."""


@dataclass(frozen=True)
class AdapterAlertExposures:
    """One replayed alert's paired science + reference exposures."""

    triggering_detection_id: str
    source_product_id: str
    native_detection_id: str
    science: ExposureInput
    reference: ExposureInput


@dataclass(frozen=True)
class AdapterStepResult:
    """All alerts the adapter produced cutouts for (empty = clean path)."""

    alerts: list[AdapterAlertExposures]
    manifest_path: Path


def _uri_to_path(uri: str) -> Path:
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        raise BridgeError(f"unsupported cutout uri scheme: {uri!r}")
    path = parsed.path
    if os.name == "nt" and path.startswith("/"):
        path = path[1:]  # file:///E:/... -> E:/...
    return Path(unquote(path))


def _verify_cutout(cut: dict[str, Any], entry_id: str) -> Path:
    uri = cut.get("uri")
    if not isinstance(uri, str) or not uri.strip():
        raise BridgeError(f"entry {entry_id}: cutout 'uri' missing")
    path = _uri_to_path(uri)
    if not path.is_file():
        raise BridgeError(f"entry {entry_id}: cutout file missing: {path}")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    expected = cut.get("sha256")
    if actual != expected:
        raise BridgeError(
            f"entry {entry_id}: sha256 mismatch for {path.name}: "
            f"manifest {expected!r}, file {actual!r}"
        )
    return path


def load_alert_exposures(manifest_path: Path | str) -> AdapterStepResult:
    """Load every manifest entry into paired science/reference exposures.

    Raises :class:`BridgeError` for a missing/malformed manifest, a missing
    product kind (resolved default Q4: the adapter emits no DIFFERENCE),
    a sha256 mismatch, or a diffextract loader failure.
    """
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        raise BridgeError(f"cutout manifest not found: {manifest_path}")
    try:
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BridgeError(f"manifest is not valid JSON: {manifest_path}: {exc}") from exc
    if not isinstance(entries, list):
        raise BridgeError(f"manifest must be a JSON array: {manifest_path}")

    alerts: list[AdapterAlertExposures] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise BridgeError(f"manifest entry {index}: expected an object")
        entry_id = str(entry.get("triggering_detection_id", f"<entry {index}>"))
        cutouts = entry.get("cutouts")
        if not isinstance(cutouts, list):
            raise BridgeError(f"entry {entry_id}: 'cutouts' must be a list")
        science_cut = next(
            (c for c in cutouts if isinstance(c, dict) and c.get("kind") == "CUTOUT_SCIENCE"),
            None,
        )
        reference_cut = next(
            (c for c in cutouts if isinstance(c, dict) and c.get("kind") == "CUTOUT_REFERENCE"),
            None,
        )
        if science_cut is None or reference_cut is None:
            raise BridgeError(
                f"entry {entry_id}: missing CUTOUT_SCIENCE/CUTOUT_REFERENCE "
                "(resolved default Q4: the adapter emits no DIFFERENCE product)"
            )
        science_path = _verify_cutout(science_cut, entry_id)
        reference_path = _verify_cutout(reference_cut, entry_id)
        try:
            science = fixture_images.load_exposure(science_path)
            reference = fixture_images.load_exposure(reference_path)
        except Exception as exc:  # diffextract's typed loader errors
            raise BridgeError(f"entry {entry_id}: diffextract loader failed: {exc}") from exc
        alerts.append(
            AdapterAlertExposures(
                triggering_detection_id=entry_id,
                source_product_id=str(entry.get("source_product_id", "")),
                native_detection_id=str(entry.get("native_detection_id", "")),
                science=science,
                reference=reference,
            )
        )
    return AdapterStepResult(alerts=alerts, manifest_path=manifest_path)

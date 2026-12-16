"""DetectionRecord -> anomaly DetectionInput bridge (task R2 step 2).

Builds a deterministic feature vector from the DetectionRecord fields
(flux, flux_error, snr, shape a/b/theta, kron_radius, quality_flags)
plus a seeded synthetic light curve keyed by detection_id, and computes
feature_hash via anomaly's OWN hashing rule
(``anomaly.feature_hash.compute_feature_hash`` - called, never
re-implemented).

Documented synthesis simplifications (TODO.md, deferred scope):
- ``sharpness``    <- min(a,b)/max(a,b) axis-ratio proxy in (0, 1]
- ``fwhm_arcsec``  <- 2 * shape.a_arcsec (documented approximation)
- ``amplitude``    <- log10(1 + flux_njy): the configured amplitude
  bound is [0, 10] while raw fluxes run to ~1e5 nJy, so a bounded log
  scaling is used (monotonic; documented)
- the light curve is a seeded perturbation (+-5% flux scaling plus
  seeded gaussian noise) of the committed baseline template - there is
  no real light-curve product in Phase 1.

The feature vector carries cutout DESCRIPTORS only; this bridge never
reads pixels (anomaly SCOPE). Bounded leaves match the anomaly config's
``features.feature_bounds`` (combined_snr, sharpness, fwhm_arcsec,
amplitude); feature groups match ``required_feature_groups``
(cutout, photometry, lightcurve) so the engine's abstention checks
pass on a well-formed record.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from pathlib import Path
from typing import Any

from anomaly.feature_hash import compute_feature_hash
from anomaly.models import DetectionInput
from diffextract.models import DetectionRecord


class BridgeError(ValueError):
    """Raised when a DetectionRecord cannot be bridged (documented error,
    never a silent fallback)."""


def synthesize_lightcurve(
    detection_id: str, template_path: str | Path
) -> list[dict[str, float]]:
    """Seeded synthetic light curve keyed by detection_id (deterministic:
    same detection_id -> byte-identical curve across runs and machines).

    Perturbs the committed baseline template by +-5% flux scaling plus
    seeded gaussian noise; timestamps and error bars are preserved.
    """
    template = json.loads(Path(template_path).read_text(encoding="utf-8"))
    if not isinstance(template, list) or not template:
        raise BridgeError(
            f"{template_path}: light-curve template must be a non-empty array"
        )
    seed = int(hashlib.sha256(detection_id.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)
    out: list[dict[str, float]] = []
    for point in template:
        flux = float(point["flux_njy"])
        perturbed = flux * (1.0 + rng.uniform(-0.05, 0.05)) + rng.gauss(
            0.0, 0.02 * abs(flux) + 0.5
        )
        out.append(
            {
                "time_mjd": float(point["time_mjd"]),
                "flux_njy": round(perturbed, 4),
                "flux_err_njy": float(point["flux_err_njy"]),
            }
        )
    return out


def lightcurve_summary(curve: list[dict[str, float]]) -> dict[str, float]:
    """Deterministic summary statistics for the lightcurve feature group."""
    fluxes = [p["flux_njy"] for p in curve]
    errs = [p["flux_err_njy"] for p in curve]
    times = [p["time_mjd"] for p in curve]
    fluxes_sorted = sorted(fluxes)
    errs_sorted = sorted(errs)
    n = len(fluxes_sorted)
    return {
        "n_points": float(n),
        "time_span_mjd": round(max(times) - min(times), 6),
        "flux_median_njy": round(fluxes_sorted[n // 2], 4),
        "flux_amplitude_njy": round(fluxes_sorted[-1] - fluxes_sorted[0], 4),
        "flux_err_median_njy": round(errs_sorted[n // 2], 4),
    }


def build_features(
    record: DetectionRecord, curve: list[dict[str, float]]
) -> dict[str, Any]:
    """Deterministic feature vector from a MEASURED DetectionRecord.

    Raises :class:`BridgeError` for records the bridge cannot synthesize
    from (non-MEASURED status, missing flux/snr/shape) - documented
    errors, never silent zeros.
    """
    photo = record.photometry
    shape = record.shape
    if photo.measurement_status != "MEASURED":
        raise BridgeError(
            f"{record.detection_id}: measurement_status "
            f"{photo.measurement_status!r} - the bridge requires a MEASURED "
            "detection (non-detections carry no flux to synthesize from)"
        )
    flux = photo.flux_njy
    snr = photo.snr
    if flux is None or snr is None:
        raise BridgeError(
            f"{record.detection_id}: MEASURED detection without flux/snr - "
            "cannot synthesize the bounded features"
        )
    a, b = shape.a_arcsec, shape.b_arcsec
    if a is None or b is None or a <= 0.0 or b <= 0.0:
        raise BridgeError(
            f"{record.detection_id}: shape axes unavailable or non-positive - "
            "cannot synthesize sharpness/fwhm"
        )
    return {
        "cutout": {
            # Descriptor only - never pixels (anomaly SCOPE).
            "descriptor": "diffextract-segmentation",
            "shape_a_arcsec": round(a, 6),
            "shape_b_arcsec": round(b, 6),
            "shape_theta_deg": (
                None if shape.theta_deg is None else round(shape.theta_deg, 6)
            ),
            "kron_radius_arcsec": (
                None if shape.kron_radius_arcsec is None
                else round(shape.kron_radius_arcsec, 6)
            ),
            "r90_arcsec": (
                None if shape.r90_arcsec is None else round(shape.r90_arcsec, 6)
            ),
            "polarity": 1 if flux >= 0.0 else -1,
            "measurement_status": photo.measurement_status,
        },
        "photometry": {
            "flux_njy": round(float(flux), 4),
            "flux_error_njy": (
                None if photo.flux_error_njy is None
                else round(float(photo.flux_error_njy), 4)
            ),
            "snr": round(float(snr), 4),
            "mag_ab": None if photo.mag_ab is None else round(float(photo.mag_ab), 6),
            "mag_error_ab": (
                None if photo.mag_error_ab is None else round(float(photo.mag_error_ab), 6)
            ),
            "limiting_flux_njy_5sigma": (
                None if photo.limiting_flux_njy_5sigma is None
                else round(float(photo.limiting_flux_njy_5sigma), 4)
            ),
            "is_upper_limit": bool(photo.is_upper_limit),
        },
        "lightcurve": lightcurve_summary(curve),
        # Bounded leaves (anomaly config features.feature_bounds):
        "combined_snr": round(float(snr), 4),
        "sharpness": round(min(b, a) / max(b, a), 6),
        "fwhm_arcsec": round(2.0 * a, 6),
        "amplitude": round(math.log10(1.0 + max(float(flux), 0.0)), 6),
        # quality_flags carried verbatim (task R2 step 2 source field):
        "quality_flags": list(record.quality_flags),
    }


def build_detection_input(
    record: DetectionRecord,
    lightcurve_template: str | Path,
) -> DetectionInput:
    """Bridge one DetectionRecord into the anomaly engine's input contract.

    ``crossmatch_result`` is None: anomaly runs BEFORE crossmatch in the
    Phase 1 chain (single pass - ``known_but_anomalous`` therefore stays
    False; the two-pass refinement is a TODO.md deferred note).
    ``local_density`` is None (no Phase 1 producer; the engine's
    crowded-field flag stays tri-state None). ``priority_inputs`` is
    None so the engine resolves them from its own config defaults
    (``priority_input_source: "config"`` - the upstream producer of
    C/R/U/F/E is unresolved in the parent docs; triage TODO item 1).
    """
    curve = synthesize_lightcurve(record.detection_id, lightcurve_template)
    features = build_features(record, curve)
    return DetectionInput(
        detection_id=record.detection_id,
        features=features,
        crossmatch_result=None,
        local_density=None,
        priority_inputs=None,
    )


def compute_bridge_feature_hash(
    record: DetectionRecord,
    features: dict[str, Any],
    anomaly_config: Any,
) -> str:
    """feature_hash via anomaly's OWN hashing rule (task R2 step 2).

    Uses exactly the inputs the anomaly engine re-derives internally
    (detection_id, features, the config-pinned model_versions, the
    schema_version and numeric_rule_version from the SAME config), so
    the hash matches the engine's and keys the injected model fixtures.
    """
    return compute_feature_hash(
        detection_id=record.detection_id,
        features=features,
        model_versions=anomaly_config.model_versions.to_dict(),
        schema_version=anomaly_config.schema_version,
        numeric_rule_version=anomaly_config.numeric_rule_version,
    )

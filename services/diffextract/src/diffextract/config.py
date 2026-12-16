"""Configuration loading and validation (R14, AC6).

Every threshold, version and constant lives in the YAML config; nothing
is hardcoded in the modules. Validation is strict: an invalid config
raises ConfigValidationError listing every problem at once, and the CLI
converts that into exit code 2 with a stderr message. There is no silent
default after config failure (same discipline as the other ASTRA
services).
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from diffextract.identity import canonical_sha256
from diffextract.models import MeasurementStatus

STATUS_POLICY_KEYS = ("saturated", "bad_astrometry", "psf_mismatch", "persistence", "ghost")
_VALID_STATUSES = {m.name for m in MeasurementStatus}


class ConfigValidationError(ValueError):
    """Raised for any invalid configuration (documented error; CLI exit 2)."""


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_section(raw: dict, name: str, errors: list[str]) -> dict | None:
    section = raw.get(name)
    if not isinstance(section, dict):
        errors.append(f"{name}: missing section (must be a mapping)")
        return None
    return section


def _num(section: dict, key: str, errors: list[str], *, lo: float | None = None,
         hi: float | None = None, finite: bool = False) -> float | None:
    name = f"{section.get('_cfgname', '?')}.{key}"
    value = section.get(key)
    if not _is_num(value):
        errors.append(f"{name}: must be a number")
        return None
    f = float(value)
    if finite and not math.isfinite(f):
        errors.append(f"{name}: must be finite")
        return None
    if lo is not None and f < lo:
        errors.append(f"{name}: must be >= {lo}, got {f}")
        return None
    if hi is not None and f > hi:
        errors.append(f"{name}: must be <= {hi}, got {f}")
        return None
    return f


def _pos(section: dict, key: str, errors: list[str]) -> float | None:
    return _num(section, key, errors, lo=None, hi=None) if False else _strict_positive(section, key, errors)


def _strict_positive(section: dict, key: str, errors: list[str]) -> float | None:
    name = f"{section.get('_cfgname', '?')}.{key}"
    value = section.get(key)
    if not _is_num(value) or not math.isfinite(float(value)) or float(value) <= 0.0:
        errors.append(f"{name}: must be a positive finite number")
        return None
    return float(value)


def _int(section: dict, key: str, errors: list[str], *, lo: int | None = None) -> int | None:
    name = f"{section.get('_cfgname', '?')}.{key}"
    value = section.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        errors.append(f"{name}: must be an integer")
        return None
    if lo is not None and value < lo:
        errors.append(f"{name}: must be >= {lo}, got {value}")
        return None
    return int(value)


def _nonempty_str(section: dict, key: str, errors: list[str]) -> str | None:
    name = f"{section.get('_cfgname', '?')}.{key}"
    value = section.get(key)
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{name}: must be a non-empty string")
        return None
    return value.strip()


def _bool(section: dict, key: str, errors: list[str]) -> bool | None:
    name = f"{section.get('_cfgname', '?')}.{key}"
    value = section.get(key)
    if not isinstance(value, bool):
        errors.append(f"{name}: must be a boolean")
        return None
    return value


def _positive_list(section: dict, key: str, errors: list[str]) -> tuple[float, ...] | None:
    name = f"{section.get('_cfgname', '?')}.{key}"
    value = section.get(key)
    if not isinstance(value, list) or not value:
        errors.append(f"{name}: must be a non-empty list")
        return None
    out: list[float] = []
    for i, v in enumerate(value):
        if not _is_num(v) or not math.isfinite(float(v)) or float(v) <= 0.0:
            errors.append(f"{name}[{i}]: must be a positive finite number")
            return None
        out.append(float(v))
    return tuple(out)


@dataclass(frozen=True)
class IdentityConfig:
    source_id: str
    source_product_id: str
    normalization_version: str
    namespace_uuid: str


@dataclass(frozen=True)
class DetectionConfig:
    snr_threshold: float
    min_npixels: int
    max_npixels: int
    detect_negative: bool
    deblend_nlevels: int
    multi_scale_sigs: tuple[float, ...]
    merge_radius_pix: float


@dataclass(frozen=True)
class RegistrationConfig:
    max_residual_arcsec: float
    max_shift_pix: float


@dataclass(frozen=True)
class ReferenceConfig:
    sigma_clip_sigma: float
    sigma_clip_iterations: int
    contamination_fraction: float


@dataclass(frozen=True)
class DifferencingConfig:
    psf_match_inflation: float
    kernel_sigma_max: float
    kernel_size_factor: int


@dataclass(frozen=True)
class PsfConfig:
    science_sigma_pix: float
    reference_sigma_pix: float
    width_ratio_min: float
    width_ratio_max: float


@dataclass(frozen=True)
class PhotometryConfig:
    aperture_radii_pix: tuple[float, ...]
    small_aperture_pix: float
    bg_inner_pix: float
    bg_outer_pix: float
    kron_factor: float
    limiting_sigma: float
    adu_to_njy: float
    zeropoint_ab: float


@dataclass(frozen=True)
class QualityConfig:
    saturation_level_adu: float
    status_policy: dict[str, str]
    systematic_floor_arcsec: float


@dataclass(frozen=True)
class HealpixConfig:
    nside: int
    ordering: str


@dataclass(frozen=True)
class EngineConfig:
    seed: int
    module_version: str
    registration_algorithm: str
    differencing_algorithm: str
    difference_sign: str
    survey: str
    filter_id: str
    bandpass_version: str


@dataclass(frozen=True)
class InjectionRecoveryConfig:
    position_tolerance_pix: float
    flux_tolerance_fraction: float


@dataclass(frozen=True)
class DiffExtractConfig:
    identity: IdentityConfig
    detection: DetectionConfig
    registration: RegistrationConfig
    reference: ReferenceConfig
    differencing: DifferencingConfig
    psf: PsfConfig
    photometry: PhotometryConfig
    quality: QualityConfig
    healpix: HealpixConfig
    engine: EngineConfig
    injection_recovery: InjectionRecoveryConfig
    raw: dict[str, Any]
    config_hash: str

    @classmethod
    def from_yaml(cls, path: str | Path) -> "DiffExtractConfig":
        path = Path(path)
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ConfigValidationError(f"{path}: invalid YAML: {exc}") from exc
        except OSError as exc:
            raise ConfigValidationError(f"{path}: cannot read config: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigValidationError(f"{path}: config must be a mapping")
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DiffExtractConfig":
        if not isinstance(raw, dict):
            raise ConfigValidationError(f"config must be a mapping, got {type(raw).__name__}")
        errors: list[str] = []

        # --- identity ---
        sec = _require_section(raw, "identity", errors)
        identity = None
        if sec is not None:
            sec = {**sec, "_cfgname": "identity"}
            source_id = _nonempty_str(sec, "source_id", errors)
            source_product_id = _nonempty_str(sec, "source_product_id", errors)
            normalization_version = _nonempty_str(sec, "normalization_version", errors)
            namespace = sec.get("namespace_uuid")
            if not isinstance(namespace, str):
                errors.append("identity.namespace_uuid: must be a string")
                namespace = None
            else:
                try:
                    uuid.UUID(namespace.strip())
                except ValueError:
                    errors.append("identity.namespace_uuid: must be a valid UUID")
                    namespace = None
            if all(v is not None for v in (source_id, source_product_id, normalization_version, namespace)):
                identity = IdentityConfig(source_id, source_product_id,
                                          normalization_version, namespace.strip())

        # --- detection ---
        sec = _require_section(raw, "detection", errors)
        detection = None
        if sec is not None:
            sec = {**sec, "_cfgname": "detection"}
            snr = _strict_positive(sec, "snr_threshold", errors)
            min_n = _int(sec, "min_npixels", errors, lo=1)
            max_n = _int(sec, "max_npixels", errors, lo=1)
            neg = _bool(sec, "detect_negative", errors)
            nlevels = _int(sec, "deblend_nlevels", errors, lo=1)
            sigs = _positive_list(sec, "multi_scale_sigs", errors)
            merge = _strict_positive(sec, "merge_radius_pix", errors)
            if snr is not None and min_n is not None and max_n is not None and max_n < min_n:
                errors.append(f"detection.max_npixels: must be >= min_npixels ({min_n}), got {max_n}")
            if all(v is not None for v in (snr, min_n, max_n, neg, nlevels, sigs, merge)):
                detection = DetectionConfig(snr, min_n, max_n, neg, nlevels, sigs, merge)

        # --- registration ---
        sec = _require_section(raw, "registration", errors)
        registration = None
        if sec is not None:
            sec = {**sec, "_cfgname": "registration"}
            resid = _strict_positive(sec, "max_residual_arcsec", errors)
            shift = _strict_positive(sec, "max_shift_pix", errors)
            if resid is not None and shift is not None:
                registration = RegistrationConfig(resid, shift)

        # --- reference ---
        sec = _require_section(raw, "reference", errors)
        reference = None
        if sec is not None:
            sec = {**sec, "_cfgname": "reference"}
            sigma = _strict_positive(sec, "sigma_clip_sigma", errors)
            iters = _int(sec, "sigma_clip_iterations", errors, lo=1)
            frac = _num(sec, "contamination_fraction", errors, lo=0.0, hi=1.0)
            if all(v is not None for v in (sigma, iters, frac)):
                reference = ReferenceConfig(sigma, iters, frac)

        # --- differencing ---
        sec = _require_section(raw, "differencing", errors)
        differencing = None
        if sec is not None:
            sec = {**sec, "_cfgname": "differencing"}
            infl = _num(sec, "psf_match_inflation", errors, lo=0.0)
            kmax = _strict_positive(sec, "kernel_sigma_max", errors)
            kfac = _int(sec, "kernel_size_factor", errors, lo=1)
            if all(v is not None for v in (infl, kmax, kfac)):
                differencing = DifferencingConfig(infl, kmax, kfac)

        # --- psf ---
        sec = _require_section(raw, "psf", errors)
        psf = None
        if sec is not None:
            sec = {**sec, "_cfgname": "psf"}
            s_sig = _strict_positive(sec, "science_sigma_pix", errors)
            r_sig = _strict_positive(sec, "reference_sigma_pix", errors)
            wmin = _strict_positive(sec, "width_ratio_min", errors)
            wmax = _strict_positive(sec, "width_ratio_max", errors)
            if wmin is not None and wmax is not None and wmax < wmin:
                errors.append(f"psf.width_ratio_max: must be >= width_ratio_min ({wmin}), got {wmax}")
            if all(v is not None for v in (s_sig, r_sig, wmin, wmax)):
                psf = PsfConfig(s_sig, r_sig, wmin, wmax)

        # --- photometry ---
        sec = _require_section(raw, "photometry", errors)
        photometry = None
        if sec is not None:
            sec = {**sec, "_cfgname": "photometry"}
            radii = _positive_list(sec, "aperture_radii_pix", errors)
            small = _strict_positive(sec, "small_aperture_pix", errors)
            bgi = _strict_positive(sec, "bg_inner_pix", errors)
            bgo = _strict_positive(sec, "bg_outer_pix", errors)
            kron = _strict_positive(sec, "kron_factor", errors)
            lim = _strict_positive(sec, "limiting_sigma", errors)
            adu = _strict_positive(sec, "adu_to_njy", errors)
            zp = sec.get("zeropoint_ab")
            if not _is_num(zp) or not math.isfinite(float(zp)):
                errors.append("photometry.zeropoint_ab: must be a finite number")
                zp = None
            else:
                zp = float(zp)
            if bgi is not None and bgo is not None and bgo <= bgi:
                errors.append(f"photometry.bg_outer_pix: must be > bg_inner_pix ({bgi}), got {bgo}")
            if radii is not None and small is not None and small not in radii:
                errors.append(
                    f"photometry.small_aperture_pix: must be one of aperture_radii_pix {list(radii)}, got {small}"
                )
            if all(v is not None for v in (radii, small, bgi, bgo, kron, lim, adu, zp)):
                photometry = PhotometryConfig(radii, small, bgi, bgo, kron, lim, adu, zp)

        # --- quality ---
        sec = _require_section(raw, "quality", errors)
        quality = None
        if sec is not None:
            sec = {**sec, "_cfgname": "quality"}
            sat = _strict_positive(sec, "saturation_level_adu", errors)
            policy_raw = sec.get("status_policy")
            policy: dict[str, str] | None = None
            if not isinstance(policy_raw, dict):
                errors.append("quality.status_policy: must be a mapping")
            else:
                policy = {}
                for key in STATUS_POLICY_KEYS:
                    value = policy_raw.get(key)
                    if value not in _VALID_STATUSES:
                        errors.append(
                            f"quality.status_policy.{key}: must be one of {sorted(_VALID_STATUSES)}, got {value!r}"
                        )
                        policy = None
                        break
                    policy[key] = str(value)
            floor = _num(sec, "systematic_floor_arcsec", errors, lo=0.0)
            if all(v is not None for v in (sat, policy, floor)):
                quality = QualityConfig(sat, policy, floor)

        # --- healpix ---
        sec = _require_section(raw, "healpix", errors)
        healpix = None
        if sec is not None:
            sec = {**sec, "_cfgname": "healpix"}
            nside = _int(sec, "nside", errors, lo=1)
            ordering = sec.get("ordering")
            if ordering not in ("ring", "nested"):
                errors.append(f"healpix.ordering: must be 'ring' or 'nested', got {ordering!r}")
                ordering = None
            if nside is not None and ordering is not None:
                healpix = HealpixConfig(nside, str(ordering))

        # --- engine ---
        sec = _require_section(raw, "engine", errors)
        engine = None
        if sec is not None:
            sec = {**sec, "_cfgname": "engine"}
            seed = sec.get("seed")
            if not isinstance(seed, int) or isinstance(seed, bool):
                errors.append("engine.seed: must be an integer")
                seed = None
            module_version = _nonempty_str(sec, "module_version", errors)
            reg_alg = _nonempty_str(sec, "registration_algorithm", errors)
            diff_alg = _nonempty_str(sec, "differencing_algorithm", errors)
            sign = _nonempty_str(sec, "difference_sign", errors)
            survey = _nonempty_str(sec, "survey", errors)
            filter_id = _nonempty_str(sec, "filter_id", errors)
            bandpass = _nonempty_str(sec, "bandpass_version", errors)
            if sign is not None and sign != "science_minus_reference":
                errors.append(
                    "engine.difference_sign: must be 'science_minus_reference' "
                    "(section 4.1: the only difference sign convention)"
                )
                sign = None
            if all(v is not None for v in (seed, module_version, reg_alg, diff_alg, sign,
                                           survey, filter_id, bandpass)):
                engine = EngineConfig(seed, module_version, reg_alg, diff_alg, sign,
                                      survey, filter_id, bandpass)

        # --- injection_recovery ---
        sec = _require_section(raw, "injection_recovery", errors)
        injection = None
        if sec is not None:
            sec = {**sec, "_cfgname": "injection_recovery"}
            pos_tol = _strict_positive(sec, "position_tolerance_pix", errors)
            flux_tol = _strict_positive(sec, "flux_tolerance_fraction", errors)
            if pos_tol is not None and flux_tol is not None:
                injection = InjectionRecoveryConfig(pos_tol, flux_tol)

        if errors:
            raise ConfigValidationError(
                "invalid configuration:\n- " + "\n- ".join(dict.fromkeys(errors))
            )

        return cls(
            identity=identity,
            detection=detection,
            registration=registration,
            reference=reference,
            differencing=differencing,
            psf=psf,
            photometry=photometry,
            quality=quality,
            healpix=healpix,
            engine=engine,
            injection_recovery=injection,
            raw=raw,
            config_hash=canonical_sha256(raw),
        )
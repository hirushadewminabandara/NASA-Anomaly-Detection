"""Pydantic and dataclass models for synthetic RAPID replay packets."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, field_validator

ProductKind = Literal[
    "SCIENCE",
    "REFERENCE",
    "DIFFERENCE",
    "MASK",
    "VARIANCE",
    "WCS",
    "PSF",
    "CUTOUT_SCIENCE",
    "CUTOUT_REFERENCE",
    "CUTOUT_DIFFERENCE",
    "SPECTRUM",
    "OTHER",
]
TimeScale = Literal["UTC", "TDB", "TCB", "UNKNOWN"]


class ProductRefModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ProductKind
    uri: str = Field(min_length=1)
    version_id: str = Field(min_length=1)
    sha256: str = Field(min_length=64, pattern=r"^[0-9a-f]{64}$")
    media_type: str = Field(min_length=1)


class ObservationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    survey: str = Field(min_length=1)
    exposure_id: str = Field(min_length=1)
    detector_id: str | None = None
    filter_id: str = Field(min_length=1)
    bandpass_version: str = Field(min_length=1)
    mjd_start: float
    mjd_mid: float
    mjd_end: float
    time_scale: TimeScale
    observer_location: str = Field(min_length=1)
    zeropoint_ab: float | None = None
    difference_sign: str = "science_minus_reference"

    @field_validator("difference_sign")
    @classmethod
    def check_sign(cls, value: str) -> str:
        if value != "science_minus_reference":
            raise ValueError("Phase 1 only permits science_minus_reference")
        return value

    @field_validator("mjd_start", "mjd_mid", "mjd_end")
    @classmethod
    def check_mjd(cls, value: float) -> float:
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("MJD values must be finite")
        return value

    @field_validator("mjd_mid")
    @classmethod
    def check_order(cls, value: float, info) -> float:
        start = info.data.get("mjd_start")
        end = info.data.get("mjd_end")
        if start is not None and value < start:
            raise ValueError("mjd_mid must not precede mjd_start")
        if end is not None and value > end:
            raise ValueError("mjd_mid must not follow mjd_end")
        return value


class SyntheticAlert(BaseModel):
    """Named synthetic native contract `rapid-replay-synthetic-v1`."""

    model_config = ConfigDict(extra="forbid")

    native_schema_id: str = Field(min_length=1)
    source_product_id: str = Field(min_length=1)
    native_detection_id: str = Field(min_length=1)
    occurred_at: datetime
    native_cursor: str | None = None
    observation: ObservationModel
    products: list[ProductRefModel] = Field(min_length=1)
    native_attributes: dict[str, str] = Field(default_factory=dict)


@dataclass(frozen=True)
class RawProduct:
    """Raw packet handed to normalization; no downstream science fields."""

    source_product_id: str
    media_type: str
    payload: bytes
    observed_at: datetime
    native_cursor: str | None
    request_context: Mapping[str, Any]
    payload_sha256: str
    source_path: Path | None = None
    record_offset: int = 0
    native_alert: SyntheticAlert | None = None


@dataclass(frozen=True)
class ReplayDescriptor:
    path: Path
    size_bytes: int
    sha256: str
    media_type: str


@dataclass(frozen=True)
class ReplayResult:
    valid_records: int
    quarantined_records: int
    skipped_records: int
    reasons: dict[str, int] = field(default_factory=dict)

    @property
    def total_seen(self) -> int:
        return self.valid_records + self.quarantined_records + self.skipped_records

"""Roman RAPID replay DataSource adapter for ASTRA Phase 1."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Iterable, Mapping

from pydantic import ValidationError

from rapid_replay_adapter.config import AdapterConfig
from rapid_replay_adapter.checkpoint import CheckpointStore, ReplayCheckpoint
from rapid_replay_adapter.models import (
    RawProduct,
    ReplayDescriptor,
    ReplayResult,
    SyntheticAlert,
)
from rapid_replay_adapter.cutouts import (
    build_manifest_entry,
    generate_cutouts_for_alert,
    write_cutout_manifest,
)
from rapid_replay_adapter.quarantine import QuarantineWriter
from rapid_replay_adapter.replay import ReplayParseError, iter_alert_payloads, iter_replay_files
from rapid_replay_adapter.schema import SchemaContract

_SCHEMA_VERSION = "astra.alert.normalized.v1"
_DETECTION_NAMESPACE = uuid.NAMESPACE_URL


@dataclass(frozen=True)
class SourceCapabilities:
    streaming: bool
    cone_search: bool
    bulk_download: bool
    epochs: bool
    images: bool
    spectra: bool
    catalogs: bool


class NativeValidationError(RuntimeError):
    """A replay packet that must be quarantined without crashing the worker."""

    def __init__(
        self,
        reason_code: str,
        detail: str,
        *,
        payload_sha256: str,
        native_schema_id: str | None = None,
        occurred_at: datetime | None = None,
    ) -> None:
        super().__init__(detail)
        self.reason_code = reason_code
        self.detail = detail
        self.payload_sha256 = payload_sha256
        self.native_schema_id = native_schema_id
        self.occurred_at = occurred_at


class RapidReplayAdapter:
    """Parent §3.1 `DataSource` implementation restricted to replay mode."""

    name = "roman_rapid"
    capabilities = SourceCapabilities(
        streaming=False,
        cone_search=False,
        bulk_download=False,
        epochs=True,
        images=True,
        spectra=False,
        catalogs=False,
    )

    def __init__(
        self,
        config: AdapterConfig,
        *,
        schema_contract: SchemaContract | None = None,
        quarantine_writer: QuarantineWriter | None = None,
        checkpoint_store: CheckpointStore | None = None,
    ) -> None:
        self.config = config
        self.schema = schema_contract or SchemaContract.load(
            config.schema_path, config.expected_schema_sha256
        )
        self.quarantine = quarantine_writer or QuarantineWriter(config.quarantine_records_path)
        self.checkpoint_store = checkpoint_store or CheckpointStore(config.checkpoint_path)
        self._checkpoint = ReplayCheckpoint()
        self._reasons: dict[str, int] = {}

    async def discover(
        self, request: Mapping[str, Any] | None = None
    ) -> AsyncIterator[ReplayDescriptor]:
        """Yield a stable descriptor list for all configured replay files."""

        del request  # Replay directory is supplied by configuration.
        for path in iter_replay_files(self.config.replay_dir):
            raw = path.read_bytes()
            yield ReplayDescriptor(
                path=path,
                size_bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(),
                media_type="application/json" if path.suffix == ".json" else "application/x-ndjson",
            )

    async def fetch(self, descriptor: ReplayDescriptor) -> AsyncIterator[RawProduct]:
        """Yield valid raw packets and quarantine poison packets without crashing.

        The adapter deliberately does not fetch product URIs. Those are references
        for downstream science modules; this package only validates the alert
        envelope and emits the parent normalized record.
        """

        file_name = descriptor.path.name
        if file_name in self._checkpoint.processed_files:
            return
        starting_offset = (
            self._checkpoint.last_record_offset
            if self._checkpoint.last_file == file_name
            else 0
        )
        for alert in iter_alert_payloads(descriptor.path):
            if alert.record_offset <= starting_offset:
                continue
            if alert.error is not None:
                self._quarantine(
                    reason_code="MALFORMED_JSON",
                    source_path=str(descriptor.path),
                    record_offset=alert.record_offset,
                    detail=str(alert.error),
                    payload_sha256=alert.payload_sha256,
                )
                self._checkpoint.mark_record(file_name, alert.record_offset)
                self.checkpoint_store.save(self._checkpoint)
                continue
            try:
                native = self._validate_native(alert.document, alert.payload_sha256)
            except NativeValidationError as exc:
                self._quarantine(
                    reason_code=exc.reason_code,
                    source_path=str(descriptor.path),
                    record_offset=alert.record_offset,
                    detail=exc.detail,
                    payload_sha256=exc.payload_sha256,
                    native_schema_id=exc.native_schema_id,
                )
                self._checkpoint.mark_record(file_name, alert.record_offset)
                self.checkpoint_store.save(self._checkpoint)
                continue
            except ReplayParseError as exc:
                self._quarantine(
                    reason_code="MALFORMED_JSON",
                    source_path=str(descriptor.path),
                    record_offset=exc.record_offset,
                    detail=str(exc),
                    payload_sha256=exc.payload_sha256,
                )
                self._checkpoint.mark_record(file_name, max(exc.record_offset, alert.record_offset))
                self.checkpoint_store.save(self._checkpoint)
                continue
            self._checkpoint.mark_record(file_name, alert.record_offset)
            yield RawProduct(
                source_product_id=native.source_product_id,
                media_type=descriptor.media_type,
                payload=alert.payload,
                observed_at=native.occurred_at,
                native_cursor=native.native_cursor,
                request_context={
                    "source_path": str(descriptor.path),
                    "record_offset": alert.record_offset,
                    "descriptor_sha256": descriptor.sha256,
                },
                payload_sha256=alert.payload_sha256,
                source_path=descriptor.path,
                record_offset=alert.record_offset,
                native_alert=native,
            )

    async def validate(self, record: Mapping[str, Any]) -> Mapping[str, Any]:
        """Validate against `astra.alert.normalized.v1.avsc`."""

        self.schema.validate(record)
        return record

    async def checkpoint(self) -> Mapping[str, Any]:
        return self.checkpoint_store.save(self._checkpoint)

    async def restore(self, checkpoint: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        """Restore a saved checkpoint or adopt the supplied mapping."""

        if checkpoint is None:
            self._checkpoint = self.checkpoint_store.restore()
        else:
            self._checkpoint = ReplayCheckpoint(
                last_file=checkpoint.get("last_file"),
                last_record_offset=int(checkpoint.get("last_record_offset", 0)),
                processed_files=list(checkpoint.get("processed_files", [])),
                updated_at=str(checkpoint.get("updated_at", "")),
            )
        return {
            "last_file": self._checkpoint.last_file,
            "last_record_offset": self._checkpoint.last_record_offset,
            "processed_files": list(self._checkpoint.processed_files),
        }

    async def health(self) -> Mapping[str, Any]:
        return {
            "source_id": self.config.source_id,
            "mode": self.config.mode,
            "healthy": True,
            "schema_sha256": self.schema.sha256,
            "schema_name": self.schema.name,
            "checkpoint_path": str(self.checkpoint_store.path),
            "checkpoint_exists": self.checkpoint_store.path.is_file(),
            "quarantine_path": str(self.quarantine.path),
            "quarantine_exists": self.quarantine.path.is_file(),
        }

    async def run(
        self,
        replay_dir: Path | str,
        *,
        output_path: Path | str | None = None,
        resume: bool = True,
        reset: bool = False,
    ) -> ReplayResult:
        """Replay all files, emit normalized JSONL, and persist a checkpoint."""

        if reset:
            self.checkpoint_store.reset()
            self._checkpoint = ReplayCheckpoint()
            for output in {
                Path(output_path) if output_path else self.config.output_records_path,
                self.quarantine.path,
            }:
                output.unlink(missing_ok=True)
            if self.config.emit_cutouts:
                cutout_dir = self.config.resolved_cutout_dir
                cutout_dir.mkdir(parents=True, exist_ok=True)
                for stale in sorted(cutout_dir.glob("*.fits")):
                    stale.unlink()
                (cutout_dir / "cutout_manifest.json").unlink(missing_ok=True)
        elif resume:
            self._checkpoint = self.checkpoint_store.restore()

        destination = Path(output_path) if output_path else self.config.output_records_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        self.quarantine.path.parent.mkdir(parents=True, exist_ok=True)

        valid = 0
        quarantined = 0
        skipped = 0
        self._reasons = {}
        cutout_entries: list[dict[str, Any]] = []

        descriptors = [
            ReplayDescriptor(
                path=path,
                size_bytes=path.stat().st_size,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                media_type="application/json" if path.suffix == ".json" else "application/x-ndjson",
            )
            for path in iter_replay_files(replay_dir)
        ]

        with destination.open("a", encoding="utf-8", newline="\n") as stream:
            for descriptor in descriptors:
                if descriptor.path.name in self._checkpoint.processed_files:
                    skipped += 1
                    continue
                before_quarantine = self._reason_count()
                async for raw in self.fetch(descriptor):
                    record = self._normalize(raw)
                    await self.validate(record)
                    stream.write(
                        json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
                    )
                    stream.flush()
                    valid += 1
                    self.checkpoint_store.save(self._checkpoint)
                    # Phase 2 FITS bridge (Option A): emit deterministic
                    # science+reference cutouts for every normalized alert
                    # (resolved default Q4: no DIFFERENCE product -
                    # diffextract computes the difference). Generation is
                    # additive; the normalized record and Avro contract are
                    # untouched (the cutout references live in the companion
                    # manifest, not in the pinned parent schema).
                    if self.config.emit_cutouts and raw.native_alert is not None:
                        products = generate_cutouts_for_alert(
                            raw.native_alert,
                            self.config.resolved_cutout_dir,
                            shape=self.config.cutout_shape_pix,
                        )
                        cutout_entries.append(
                            build_manifest_entry(
                                raw.native_alert,
                                products,
                                triggering_detection_id=record["triggering_detection_id"],
                            )
                        )
                after_quarantine = self._reason_count()
                quarantined += after_quarantine - before_quarantine
                self._checkpoint.mark_file_complete(descriptor.path.name)
                self.checkpoint_store.save(self._checkpoint)

        manifest_path = self.config.resolved_cutout_dir / "cutout_manifest.json"
        if self.config.emit_cutouts and (
            cutout_entries or manifest_path.exists()
        ):
            write_cutout_manifest(manifest_path, cutout_entries)

        return ReplayResult(
            valid_records=valid,
            quarantined_records=quarantined,
            skipped_records=skipped,
            reasons=dict(self._reasons),
        )

    def _validate_native(self, document: Any, payload_sha256: str) -> SyntheticAlert:
        if not isinstance(document, dict):
            raise NativeValidationError(
                "MISSING_REQUIRED_FIELD",
                "native packet must be a JSON object",
                payload_sha256=payload_sha256,
            )
        native_schema_id = document.get("native_schema_id")
        if native_schema_id != self.config.native_schema_id:
            raise NativeValidationError(
                "UNKNOWN_SCHEMA_VERSION",
                f"expected {self.config.native_schema_id}, received {native_schema_id!r}",
                payload_sha256=payload_sha256,
                native_schema_id=str(native_schema_id) if native_schema_id else None,
            )
        try:
            alert = SyntheticAlert.model_validate(document)
        except ValidationError as exc:
            locations = [".".join(str(part) for part in error["loc"]) for error in exc.errors()]
            raise NativeValidationError(
                "MISSING_REQUIRED_FIELD",
                f"invalid required fields: {', '.join(locations)}",
                payload_sha256=payload_sha256,
                native_schema_id=str(native_schema_id),
            ) from exc
        supplied = {product.kind for product in alert.products}
        missing = sorted(set(self.config.required_product_kinds) - supplied)
        if missing:
            raise NativeValidationError(
                "MISSING_PRODUCT",
                f"missing required product kinds: {', '.join(missing)}",
                payload_sha256=payload_sha256,
                native_schema_id=alert.native_schema_id,
                occurred_at=alert.occurred_at,
            )
        return alert

    def _normalize(self, raw: RawProduct) -> dict[str, Any]:
        native = raw.native_alert
        if native is None:
            raise RuntimeError("internal error: RawProduct lacks a validated native alert")

        detection_name = (
            f"astra://detection/{self.config.source_id}/{native.source_product_id}/"
            f"{native.native_detection_id}/{self.config.normalization_version}"
        )
        detection_id = str(uuid.uuid5(_DETECTION_NAMESPACE, detection_name))
        idempotency_key = hashlib.sha256(
            "\0".join(
                [
                    self.config.source_id,
                    native.source_product_id,
                    native.native_detection_id,
                    native.native_schema_id,
                    self.config.normalization_version,
                    raw.payload_sha256,
                ]
            ).encode("utf-8")
        ).hexdigest()
        event_id = str(uuid.uuid5(_DETECTION_NAMESPACE, f"astra://event/{idempotency_key}"))
        run_id = str(
            uuid.uuid5(
                _DETECTION_NAMESPACE,
                f"astra://run/{self.config.config_hash}/{self.config.normalization_version}",
            )
        )
        trace_id = str(
            uuid.uuid5(_DETECTION_NAMESPACE, f"astra://trace/{idempotency_key}")
        )
        occurred_ms = int(native.occurred_at.timestamp() * 1000)
        record: dict[str, Any] = {
            "schema_version": _SCHEMA_VERSION,
            "event_id": event_id,
            "event_type": "ALERT_NORMALIZED",
            # Replay mode has no live receipt timestamp. The native occurred_at
            # value is used until a live ingestion contract supplies one.
            "occurred_at": occurred_ms,
            "received_at": occurred_ms,
            "run_id": run_id,
            "causation_id": None,
            "trace_id": trace_id,
            "idempotency_key": idempotency_key,
            "payload_sha256": raw.payload_sha256,
            "source_id": self.config.source_id,
            "source_product_id": native.source_product_id,
            "native_schema_id": native.native_schema_id,
            "native_cursor": native.native_cursor,
            "observation": native.observation.model_dump(mode="json"),
            "triggering_detection_id": detection_id,
            "products": [product.model_dump(mode="json") for product in native.products],
            "provenance": {
                "adapter_version": self.config.adapter_version,
                "normalization_version": self.config.normalization_version,
                "code_commit": self.config.code_commit,
                "container_digest": self.config.container_digest,
                "config_hash": self.config.config_hash,
                "raw_manifest_uri": f"replay://raw/{raw.payload_sha256}",
            },
            "native_attributes": {
                **native.native_attributes,
                "native_detection_id": native.native_detection_id,
            },
        }
        return record

    def _quarantine(
        self,
        *,
        reason_code: str,
        source_path: str,
        record_offset: int,
        detail: str,
        payload_sha256: str | None = None,
        native_schema_id: str | None = None,
        occurred_at: datetime | None = None,
    ) -> None:
        self.quarantine.append(
            reason_code=reason_code,
            source_path=source_path,
            record_offset=record_offset,
            detail=detail,
            payload_sha256=payload_sha256,
            native_schema_id=native_schema_id,
            occurred_at=occurred_at,
        )
        self._reasons[reason_code] = self._reasons.get(reason_code, 0) + 1

    def _reason_count(self) -> int:
        return sum(self._reasons.values())


def adapter_from_yaml(config_path: Path | str) -> RapidReplayAdapter:
    return RapidReplayAdapter(AdapterConfig.from_yaml(config_path))


def iter_descriptor_names(descriptors: Iterable[ReplayDescriptor]) -> list[str]:
    return [descriptor.path.name for descriptor in descriptors]

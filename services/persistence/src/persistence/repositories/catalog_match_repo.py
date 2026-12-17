"""CatalogMatchRepository (D4): per-catalog crossmatch result rows for an
assertion (parent 4.7 catalog_matches). The API is shaped to accept the
crossmatch service's own per-catalog results in a later wiring tract.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from typing import Protocol, runtime_checkable

from persistence.db import transaction
from persistence.errors import UniqueViolation
from persistence.in_memory import InMemoryBackend
from persistence.models import CatalogMatch

_COLUMNS = (
    "match_id", "assertion_id", "catalog_name", "catalog_release", "catalog_object_id",
    "hypothesis", "coverage_status", "search_radius_arcsec", "separation_arcsec",
    "propagated_position", "likelihood_ratio", "identity_posterior", "confidence_tier",
    "query_manifest_uri", "response_sha256", "details",
)


@runtime_checkable
class CatalogMatchRepository(Protocol):
    def insert_matches(self, assertion_id: str, matches: list[CatalogMatch]) -> list[CatalogMatch]: ...
    def get_matches_by_assertion(self, assertion_id: str) -> list[CatalogMatch]: ...


def _row_to_match(row: sqlite3.Row) -> CatalogMatch:
    return CatalogMatch(
        match_id=row["match_id"],
        assertion_id=row["assertion_id"],
        catalog_name=row["catalog_name"],
        catalog_release=row["catalog_release"],
        catalog_object_id=row["catalog_object_id"],
        hypothesis=row["hypothesis"],
        coverage_status=row["coverage_status"],
        search_radius_arcsec=row["search_radius_arcsec"],
        separation_arcsec=row["separation_arcsec"],
        propagated_position=json.loads(row["propagated_position"]) if row["propagated_position"] is not None else None,
        likelihood_ratio=row["likelihood_ratio"],
        identity_posterior=row["identity_posterior"],
        confidence_tier=row["confidence_tier"],
        query_manifest_uri=row["query_manifest_uri"],
        response_sha256=row["response_sha256"],
        details=json.loads(row["details"]),
    )


def _match_values(m: CatalogMatch) -> tuple:
    return (
        m.match_id, m.assertion_id, m.catalog_name, m.catalog_release, m.catalog_object_id,
        m.hypothesis, m.coverage_status, m.search_radius_arcsec, m.separation_arcsec,
        json.dumps(m.propagated_position, ensure_ascii=False) if m.propagated_position is not None else None,
        m.likelihood_ratio, m.identity_posterior, m.confidence_tier,
        m.query_manifest_uri, m.response_sha256, json.dumps(m.details, ensure_ascii=False),
    )


class SqliteCatalogMatchRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def insert_matches(self, assertion_id: str, matches: list[CatalogMatch]) -> list[CatalogMatch]:
        stamped = [replace(m, assertion_id=assertion_id) for m in matches]
        with transaction(self._conn) as conn:
            try:
                conn.executemany(
                    f"INSERT INTO catalog_matches ({', '.join(_COLUMNS)}) "
                    f"VALUES ({', '.join('?' * len(_COLUMNS))})",
                    [_match_values(m) for m in stamped],
                )
            except sqlite3.IntegrityError as exc:
                raise UniqueViolation(str(exc)) from exc
        return stamped

    def get_matches_by_assertion(self, assertion_id: str) -> list[CatalogMatch]:
        rows = self._conn.execute(
            "SELECT * FROM catalog_matches WHERE assertion_id = ? ORDER BY catalog_name, match_id",
            (assertion_id,),
        ).fetchall()
        return [_row_to_match(r) for r in rows]


class InMemoryCatalogMatchRepository:
    def __init__(self, backend: InMemoryBackend) -> None:
        self._b = backend

    def insert_matches(self, assertion_id: str, matches: list[CatalogMatch]) -> list[CatalogMatch]:
        stamped = [replace(m, assertion_id=assertion_id) for m in matches]
        for m in stamped:
            if m.match_id in self._b.catalog_matches:
                raise UniqueViolation(
                    f"UNIQUE constraint failed: catalog_matches.match_id ({m.match_id!r})"
                )
            self._b.catalog_matches[m.match_id] = replace(m)
        return stamped

    def get_matches_by_assertion(self, assertion_id: str) -> list[CatalogMatch]:
        items = [m for m in self._b.catalog_matches.values() if m.assertion_id == assertion_id]
        return sorted(items, key=lambda m: (m.catalog_name, m.match_id))
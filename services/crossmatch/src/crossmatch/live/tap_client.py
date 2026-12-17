"""TAP sync/async query client + VOTable parsing (stdlib only).

Sync TAP (the per-candidate path): POST <endpoint>/sync with the form
fields ``request=doQuery``, ``lang=ADQL``, ``query=<ADQL>``,
``format=votable`` (IVOA TAP; the Gaia and CDS SIMBAD endpoints both accept
this form). Async TAP (Gaia large jobs, parent 3.2): submit -> poll with
2-60 s backoff -> fetch results. The exact async field names follow IVOA
TAP 1.1 as implemented here and are a first-live-run validation item
(PHASE2_LIVE_CATALOG_SCOPE.md PoC boundary 3); per-candidate crossmatch
uses the sync path only.

VOTable parsing: TABLEDATA via ``xml.etree``; a BINARY2/BINARY response
raises :class:`TapError` - the binary decoder is a documented boundary
(scope note boundary 1), but the failure is explicit (the adapter reports
QUERY_FAILED with the reason), never a silent zero (parent 3.2). Malformed
XML or an unexpected shape raises :class:`TapError` likewise.
"""

from __future__ import annotations

import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Callable

from crossmatch.live.http_client import HttpClient


class TapError(RuntimeError):
    """Typed TAP/VOTable failure -> adapter QUERY_FAILED with reason."""


@dataclass(frozen=True)
class TapResult:
    rows: list[dict[str, Any]]
    raw: bytes
    headers: dict[str, str] = field(default_factory=dict)


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _convert(value: str, datatype: str) -> Any:
    if value == "":
        return None  # NULL in TAP
    dt = datatype.lower()
    if dt in ("int", "long", "short", "byte"):
        try:
            return int(value)
        except ValueError:
            return value  # drift: caller's required-column check catches it
    if dt in ("float", "double", "floatcomplex"):
        try:
            return float(value)
        except ValueError:
            return value
    return value


def parse_votable(xml_bytes: bytes) -> list[dict[str, Any]]:
    """Parse VOTable TABLEDATA into row dicts. Raises TapError on malformed
    XML or a non-VOTable root."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise TapError(f"malformed VOTable: {exc}") from exc
    if _local(root.tag) != "VOTABLE":
        raise TapError(f"not a VOTable (root {_local(root.tag)!r})")

    fields: list[tuple[str, str]] = []
    rows: list[dict[str, Any]] = []
    for element in root.iter():
        name = _local(element.tag)
        if name == "FIELD" and element.get("name"):
            fields.append((element.get("name"), (element.get("datatype") or "char").lower()))
        elif name == "DATA":
            for block in element:
                block_name = _local(block.tag)
                if block_name in ("BINARY2", "BINARY"):
                    raise TapError(
                        f"VOTable uses {block_name} serialization (binary stream); "
                        "the TAP client parses TABLEDATA only - BINARY2 is a "
                        "documented boundary (PHASE2_LIVE_CATALOG_SCOPE.md PoC "
                        "boundary 1). Raising explicitly so the adapter reports "
                        "QUERY_FAILED with a reason, never a silent zero (parent 3.2)."
                    )
                if block_name != "TABLEDATA":
                    continue
                for tr in block:
                    if _local(tr.tag) != "TR":
                        continue
                    cells = [
                        (td.text or "").strip()
                        for td in tr
                        if _local(td.tag) == "TD"
                    ]
                    row: dict[str, Any] = {}
                    for (field_name, datatype), cell in zip(fields, cells):
                        row[field_name] = _convert(cell, datatype)
                    rows.append(row)
    return rows


class TapClient:
    """Sync + async TAP over an :class:`HttpClient` (3.3 retry policy)."""

    def __init__(
        self,
        http: HttpClient,
        *,
        poll_backoff_s: tuple[float, float] = (2.0, 60.0),
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = http
        self._poll_backoff = poll_backoff_s
        self._clock = clock
        self._sleep = sleep
        #: Last async job id (3.3: a cancelled job retains query + job id).
        self.last_job_id: str | None = None
        self.last_adql: str | None = None

    def _url(self, path: str) -> str:
        endpoint = self._http_endpoint
        return f"{endpoint.rstrip('/')}/{path.lstrip('/')}"

    _http_endpoint: str = ""

    def set_endpoint(self, endpoint: str) -> None:
        self._http_endpoint = endpoint

    def sync_query(self, adql: str) -> TapResult:
        self.last_adql = adql
        form = urllib.parse.urlencode(
            {"request": "doQuery", "lang": "ADQL", "query": adql, "format": "votable"}
        ).encode("ascii")
        resp = self._http.request(
            "POST",
            self._url("sync"),
            data=form,
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        if resp.status != 200:
            raise TapError(f"TAP sync returned HTTP {resp.status}")
        return TapResult(rows=parse_votable(resp.body), raw=resp.body, headers=resp.headers)

    def async_query(self, adql: str, *, max_wait_s: float = 300.0) -> TapResult:
        """Submit -> poll (2-60 s backoff, 3.2) -> fetch results."""
        self.last_adql = adql
        submit = urllib.parse.urlencode(
            {"request": "submit", "lang": "ADQL", "query": adql}
        ).encode("ascii")
        resp = self._http.request(
            "POST",
            self._url("async"),
            data=submit,
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        job_id = self._extract_job_id(resp.body)
        if not job_id:
            raise TapError("TAP async submit returned no job id")
        self.last_job_id = job_id

        waited = 0.0
        delay = self._poll_backoff[0]
        while True:
            phase_resp = self._http.request(
                "POST",
                self._url("async"),
                data=urllib.parse.urlencode({"request": "phase", "jobid": job_id}).encode("ascii"),
                headers={"content-type": "application/x-www-form-urlencoded"},
            )
            phase = self._extract_text(phase_resp.body).upper()
            if phase == "COMPLETED":
                break
            if phase in ("ERROR", "FAILED", "ABORTED", "UNKNOWN"):
                raise TapError(f"TAP async job {job_id} phase: {phase}")
            if waited >= max_wait_s:
                raise TapError(
                    f"TAP async job {job_id} did not complete within {max_wait_s}s"
                )
            self._sleep(delay)
            waited += delay
            delay = min(self._poll_backoff[1], delay * 2.0)

        results = self._http.request(
            "GET",
            self._url(f"async?jobid={urllib.parse.quote(job_id)}&phase=results"),
        )
        if results.status != 200:
            raise TapError(f"TAP async results returned HTTP {results.status}")
        return TapResult(rows=parse_votable(results.body), raw=results.body, headers=results.headers)

    @staticmethod
    def _extract_job_id(body: bytes) -> str | None:
        text = body.decode("utf-8", errors="replace").strip()
        if text.startswith("<"):
            try:
                rows = parse_votable(body)
            except TapError:
                return None
            for row in rows:
                for key in ("jobid", "jobref", "job_id"):
                    if row.get(key):
                        return str(row[key])
            return None
        return text or None

    @staticmethod
    def _extract_text(body: bytes) -> str:
        text = body.decode("utf-8", errors="replace").strip()
        if text.startswith("<"):
            try:
                rows = parse_votable(body)
            except TapError:
                return ""
            for row in rows:
                for key in ("phase", "text"):
                    if row.get(key):
                        return str(row[key])
            return ""
        return text
"""TAP sync/async query client + VOTable parsing (stdlib only).

Sync TAP (the per-candidate path): POST <endpoint>/sync with the form
fields ``request=doQuery``, ``lang=ADQL``, ``query=<ADQL>``,
``format=votable`` (IVOA TAP; the Gaia and CDS SIMBAD endpoints both accept
this form). Async TAP (Gaia large jobs, parent 3.2): submit -> poll with
2-60 s backoff -> fetch results. The exact async field names follow IVOA
TAP 1.1 as implemented here and are a first-live-run validation item
(PHASE2_LIVE_CATALOG_SCOPE.md PoC boundary 3); per-candidate crossmatch
uses the sync path only.

VOTable parsing: TABLEDATA and BINARY2 via ``xml.etree`` + ``struct``.
The BINARY2 wire model (per-row MSB-first NULL bitmap, big-endian numeric
values, 4-byte big-endian length-prefixed variable strings, ASCII T/F/?
booleans, 0x08-bit ``bit`` values) follows the IVOA VOTable 1.3+ BINARY2
serialization and was cross-checked byte-for-byte against
``astropy.io.votable``'s reader (astropy 8.0.3, the reference VO
implementation) before commit. Legacy BINARY (pre-1.3) and array columns
raise :class:`TapError` - documented boundaries (scope note boundary 1,
crossmatch TODO note 14); the failure is explicit (the adapter reports
QUERY_FAILED with the reason), never a silent zero (parent 3.2). Malformed
XML, bad base64, or a truncated stream raises :class:`TapError` likewise.
"""

from __future__ import annotations

import base64
import binascii
import re
import struct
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


def _b2_value(datatype: str, arraysize: str | None, take: Callable[[int], bytes]) -> Any:
    """Read one BINARY2 value from the stream via ``take(n)``.

    Wire model (cross-checked against astropy.io.votable 8.0.3):
      bit                 1 byte; True when the 0x08 bit is set
      boolean             1 ASCII byte: T/t/1 true, F/f/0 false, ?/NUL/space NULL
      byte                1 byte signed (legacy VOTable 1.1 datatype)
      unsignedByte        1 byte unsigned
      short / int / long  2/4/8 bytes big-endian signed
      float / double      4/8 bytes big-endian
      floatComplex        8 bytes big-endian (re, im)
      doubleComplex       16 bytes big-endian (re, im)
      char "*"            4-byte big-endian length + ASCII bytes
      char N              N bytes, NUL-padded
      unicodeChar "*"     4-byte big-endian length (UTF-16 code units) + UTF-16-BE
      unicodeChar N       2N bytes UTF-16-BE, NUL-padded
    """
    datatype = datatype.lower()  # parse_votable lowercases; defensive for direct callers
    if arraysize not in (None, "*") and datatype not in ("char", "unicodechar"):
        raise TapError(
            f"BINARY2 array columns are not supported (datatype {datatype!r}, "
            f"arraysize {arraysize!r})"
        )
    if datatype == "bit":
        return bool(take(1)[0] & 0x08)
    if datatype == "boolean":
        byte = take(1)
        if byte in (b"T", b"t", b"1"):
            return True
        if byte in (b"F", b"f", b"0"):
            return False
        if byte in (b"?", b"\x00", b" "):
            return None
        raise TapError(f"invalid boolean byte {byte!r} in BINARY2 stream")
    if datatype == "byte":
        return struct.unpack(">b", take(1))[0]
    if datatype == "unsignedbyte":
        return take(1)[0]
    if datatype == "short":
        return struct.unpack(">h", take(2))[0]
    if datatype == "int":
        return struct.unpack(">i", take(4))[0]
    if datatype == "long":
        return struct.unpack(">q", take(8))[0]
    if datatype == "float":
        return struct.unpack(">f", take(4))[0]
    if datatype == "double":
        return struct.unpack(">d", take(8))[0]
    if datatype == "floatcomplex":
        re_part, im_part = struct.unpack(">ff", take(8))
        return complex(re_part, im_part)
    if datatype == "doublecomplex":
        re_part, im_part = struct.unpack(">dd", take(16))
        return complex(re_part, im_part)
    if datatype == "char":
        if arraysize in (None, "*"):
            (length,) = struct.unpack(">I", take(4))
            raw = take(length)
        else:
            raw = take(int(arraysize)).split(b"\x00", 1)[0]
        try:
            return raw.decode("ascii")
        except UnicodeDecodeError as exc:
            raise TapError(f"invalid char value in BINARY2 stream: {exc}") from exc
    if datatype == "unicodechar":
        if arraysize in (None, "*"):
            (units,) = struct.unpack(">I", take(4))
            raw = take(2 * units)
        else:
            raw = take(2 * int(arraysize))
            cut = raw.find(b"\x00\x00")
            if cut != -1:
                raw = raw[:cut]
            if len(raw) % 2:
                raw = raw[:-1]
        try:
            return raw.decode("utf_16_be")
        except UnicodeDecodeError as exc:
            raise TapError(f"invalid unicodeChar value in BINARY2 stream: {exc}") from exc
    raise TapError(f"unsupported VOTable datatype {datatype!r} in BINARY2 stream")


def _parse_binary2(
    payload: bytes, fields: list[tuple[str, str, str | None]]
) -> list[dict[str, Any]]:
    """Decode a BINARY2 payload into row dicts (NULL -> None throughout).

    Per row: ceil(len(fields)/8)-byte MSB-first NULL bitmap (bit 1 = NULL),
    then one value per field in FIELD order (no per-value null flags).
    Rows are not counted - decoding runs until the stream is exhausted.

    NULL normalization: a set bitmap bit yields None for any datatype;
    char/unicodeChar additionally normalize empty values to None (astropy
    ignores the bitmap for strings - its issue 8995 - and returns ''
    unmasked; this decoder normalizes to None, matching the TABLEDATA
    path's empty-cell -> None rule).
    """
    n_fields = len(fields)
    if n_fields == 0:
        return []
    bitmap_len = (n_fields + 7) // 8
    total = len(payload)
    pos = 0

    def take(n: int) -> bytes:
        nonlocal pos
        if pos + n > total:
            raise TapError(
                f"truncated BINARY2 stream (needed {n} bytes at offset {pos}, "
                f"{total} available)"
            )
        chunk = payload[pos:pos + n]
        pos += n
        return chunk

    rows: list[dict[str, Any]] = []
    while pos < total:
        mask_bits = take(bitmap_len)
        row: dict[str, Any] = {}
        for i, (name, datatype, arraysize) in enumerate(fields):
            is_null = bool(mask_bits[i // 8] >> (7 - i % 8) & 1)
            value = _b2_value(datatype, arraysize, take)
            if is_null or value == "":
                row[name] = None
            else:
                row[name] = value
        rows.append(row)
    return rows


def parse_votable(xml_bytes: bytes) -> list[dict[str, Any]]:
    """Parse VOTable TABLEDATA or BINARY2 into row dicts. Raises TapError
    on malformed XML, a non-VOTable root, legacy BINARY, array columns,
    bad base64, or a truncated binary stream."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise TapError(f"malformed VOTable: {exc}") from exc
    if _local(root.tag) != "VOTABLE":
        raise TapError(f"not a VOTable (root {_local(root.tag)!r})")

    fields: list[tuple[str, str, str | None]] = []
    rows: list[dict[str, Any]] = []
    for element in root.iter():
        name = _local(element.tag)
        if name == "FIELD":
            field_name = element.get("name")
            if field_name:
                fields.append((
                    field_name,
                    (element.get("datatype") or "char").lower(),
                    element.get("arraysize"),
                ))
        elif name == "DATA":
            for block in element:
                block_name = _local(block.tag)
                if block_name == "BINARY":
                    raise TapError(
                        "VOTable uses legacy BINARY serialization (pre-1.3); "
                        "the TAP client decodes TABLEDATA and BINARY2 only. "
                        "Raising explicitly so the adapter reports QUERY_FAILED "
                        "with a reason, never a silent zero (parent 3.2)."
                    )
                if block_name == "BINARY2":
                    parts = [block.text or ""]
                    for child in block.iter():
                        if child is not block:
                            parts.append(child.text or "")
                    text = re.sub(r"\s+", "", "".join(parts))
                    try:
                        payload = base64.b64decode(text, validate=True)
                    except (binascii.Error, ValueError) as exc:
                        raise TapError(f"invalid base64 in BINARY2 stream: {exc}") from exc
                    rows.extend(_parse_binary2(payload, fields))
                    continue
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
                    for (field_name, datatype, _arrsize), cell in zip(fields, cells):
                        row[field_name] = _convert(cell, datatype)
                    rows.append(row)
    return rows


def parse_csv(body: bytes, delimiter: str = ",") -> list[dict[str, Any]]:
    """Parse a csv/tsv TAP sync response into row dicts (stdlib csv).

    Values come back as strings; the adapter's as_float/_required_float coerce
    the numeric ones. Used for catalogs whose VOTable default serialization is
    unsupported by the VOTable decoder (e.g. NED objdir returns pre-1.3 BINARY,
    which tap_client rejects by design); csv/tsv responses are plain text.
    """
    import csv as _csv
    import io as _io
    text = body.decode("utf-8", errors="replace")
    reader = _csv.DictReader(_io.StringIO(text), delimiter=delimiter)
    return [dict(row) for row in reader]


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

    def sync_query(self, adql: str, fmt: str = "votable") -> TapResult:
        self.last_adql = adql
        form = urllib.parse.urlencode(
            {"request": "doQuery", "lang": "ADQL", "query": adql, "format": fmt}
        ).encode("ascii")
        resp = self._http.request(
            "POST",
            self._url("sync"),
            data=form,
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
        if resp.status != 200:
            raise TapError(f"TAP sync returned HTTP {resp.status}")
        # Parse by ACTUAL response content: an XML body is a VOTable
        # (TABLEDATA/BINARY2); a plain-text body is csv/tsv. Keeps the offline
        # mock (VOTable) path working while a catalog can request csv.
        body = resp.body
        if body.lstrip()[:1] == b"<":
            rows = parse_votable(body)
        else:
            rows = parse_csv(body, "\t" if fmt == "tsv" else ",")
        return TapResult(rows=rows, raw=body, headers=resp.headers)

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
"""TAP client tests: ADQL form contract, VOTable parsing, async flow.

The sync path runs against the offline mock server (real urllib transport);
the async flow uses a scripted transport (submit -> poll -> fetch).
"""

from __future__ import annotations

import base64
import struct
import urllib.parse
from pathlib import Path

import pytest

from crossmatch.live.http_client import HttpClient
from crossmatch.live.tap_client import TapClient, TapError, parse_votable
from live_mock import MockResponse, MockTapServer

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "live"


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class ScriptedTransport:
    def __init__(self, responses: list) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, method, url, data, headers, timeout):
        self.calls.append({"method": method, "url": url, "data": data})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        status, resp_headers, body = item
        return status, resp_headers, body


def test_sync_query_form_and_votable_via_mock() -> None:
    votable = (FIXTURES / "gaia_match.votable").read_bytes()
    with MockTapServer([MockResponse(body=votable)]) as server:
        client = HttpClient()  # real urllib transport
        tap = TapClient(client)
        tap.set_endpoint(server.endpoint)
        result = tap.sync_query("SELECT source_id FROM gaiadr4.gaia_source")

        assert len(result.rows) == 2
        assert result.raw == votable
        request = server.requests[0]
        assert request["method"] == "POST"
        assert request["path"] == "/tap/sync"
        form = urllib.parse.unquote_plus(request["body"].decode("ascii"))
        assert "request=doQuery" in form
        assert "lang=ADQL" in form
        assert "format=votable" in form
        assert "SELECT source_id FROM gaiadr4.gaia_source" in form


def test_parses_votable_fixture() -> None:
    rows = parse_votable((FIXTURES / "gaia_match.votable").read_bytes())
    assert len(rows) == 2
    row = rows[0]
    assert row["source_id"] == "4273057936587503104"
    assert row["ra"] == pytest.approx(150.0001)
    assert row["dec"] == pytest.approx(2.00005)
    assert row["pmra"] == pytest.approx(-10.5)
    assert row["phot_g_mean_mag"] == pytest.approx(15.5)
    assert row["ref_epoch"] == pytest.approx(2017.5)


def test_empty_votable_parses_to_no_rows() -> None:
    rows = parse_votable((FIXTURES / "gaia_empty.votable").read_bytes())
    assert rows == []


def test_malformed_votable_raises_tap_error() -> None:
    with pytest.raises(TapError, match="malformed VOTable"):
        parse_votable((FIXTURES / "gaia_malformed.votable").read_bytes())


def test_non_votable_root_raises() -> None:
    with pytest.raises(TapError, match="not a VOTable"):
        parse_votable(b"<html><body>nope</body></html>")


# --- BINARY2 wire-model helpers (post-queue cleanup: BINARY2 decoder) -----
# The payload builders below encode the validated wire model (per-row
# MSB-first NULL bitmap, big-endian numerics, 4-byte BE length-prefixed var
# strings, ASCII T/F/? booleans, 0x08-bit bit values). The model was derived
# from the IVOA VOTable 1.3+ BINARY2 serialization and cross-checked
# byte-for-byte against astropy.io.votable's reader (astropy 8.0.3) before
# commit - see crossmatch TODO note 14 and tap_client._b2_value.


def _b2_bitmap(null_flags: list[bool]) -> bytes:
    out = bytearray((len(null_flags) + 7) // 8)
    for i, is_null in enumerate(null_flags):
        if is_null:
            out[i // 8] |= 0x80 >> (i % 8)
    return bytes(out)


def _b2_payload(fields: list[tuple[str, str, str | None]], rows: list[list]) -> bytes:
    payload = b""
    for row in rows:
        payload += _b2_bitmap([v is None for v in row])
        for (_name, dt, arrsize), v in zip(fields, row):
            dt = dt.lower()
            if v is None:
                if dt == "boolean":
                    payload += b"?"
                    continue
                if dt == "bit":
                    v = False
                elif dt in ("char", "unicodechar"):
                    v = ""
                elif dt in ("floatcomplex", "doublecomplex"):
                    v = (0.0, 0.0)
                else:
                    v = 0
            if dt == "boolean":
                payload += b"T" if v else b"F"
            elif dt == "bit":
                payload += b"\x08" if v else b"\x00"
            elif dt == "char":
                if arrsize in (None, "*"):
                    raw = v.encode("ascii")
                    payload += struct.pack(">I", len(raw)) + raw
                else:
                    payload += v.encode("ascii").ljust(int(arrsize), b"\x00")[: int(arrsize)]
            elif dt == "unicodechar":
                enc = v.encode("utf_16_be")
                if arrsize in (None, "*"):
                    payload += struct.pack(">I", len(enc) // 2) + enc
                else:
                    payload += enc.ljust(2 * int(arrsize), b"\x00")[: 2 * int(arrsize)]
            elif dt == "unsignedbyte":
                payload += struct.pack(">B", v)
            elif dt == "short":
                payload += struct.pack(">h", v)
            elif dt == "int":
                payload += struct.pack(">i", v)
            elif dt == "long":
                payload += struct.pack(">q", v)
            elif dt == "float":
                payload += struct.pack(">f", v)
            elif dt == "double":
                payload += struct.pack(">d", v)
            elif dt == "floatcomplex":
                payload += struct.pack(">ff", v[0], v[1])
            elif dt == "doublecomplex":
                payload += struct.pack(">dd", v[0], v[1])
            else:
                raise AssertionError(f"test builder: unsupported {dt}")
    return payload


def _b2_votable(
    fields: list[tuple[str, str, str | None]],
    rows: list[list],
    *,
    stream: bool = True,
) -> bytes:
    field_xml = "".join(
        f'<FIELD name="{n}" datatype="{d}"' + (f' arraysize="{a}"' if a else "") + "/>"
        for n, d, a in fields
    )
    b64 = base64.b64encode(_b2_payload(fields, rows)).decode("ascii")
    data = (
        f'<BINARY2><STREAM encoding="base64">{b64}</STREAM></BINARY2>'
        if stream
        else f'<BINARY2 base64="true">{b64}</BINARY2>'
    )
    return (
        '<?xml version="1.0"?>\n'
        '<VOTABLE version="1.3" xmlns="http://www.ivoa.net/xml/VOTable/v1.3">'
        f"<RESOURCE><TABLE>{field_xml}<DATA>{data}</DATA></TABLE></RESOURCE></VOTABLE>"
    ).encode("utf-8")


def _b2_xml_with_raw(fields_xml: str, stream_inner: str) -> bytes:
    return (
        '<?xml version="1.0"?>\n'
        '<VOTABLE version="1.3" xmlns="http://www.ivoa.net/xml/VOTable/v1.3">'
        f"<RESOURCE><TABLE>{fields_xml}<DATA>{stream_inner}</DATA></TABLE></RESOURCE></VOTABLE>"
    ).encode("utf-8")


def test_binary2_core_roundtrip() -> None:
    fields = [("id", "char", "*"), ("n", "int", None), ("x", "double", None)]
    rows = [
        ["src_1", 42, 1.5],
        [None, 7, None],
        ["src_3", None, 2.25],
        ["src_4", -5, 1.0 / 3.0],
    ]
    parsed = parse_votable(_b2_votable(fields, rows))
    assert parsed == [
        {"id": "src_1", "n": 42, "x": 1.5},
        {"id": None, "n": 7, "x": None},
        {"id": "src_3", "n": None, "x": 2.25},
        {"id": "src_4", "n": -5, "x": 1.0 / 3.0},
    ]


def test_binary2_int_widths() -> None:
    fields = [
        ("a", "unsignedByte", None),
        ("b", "short", None),
        ("d", "int", None),
        ("f", "long", None),
    ]
    rows = [
        [0, -32768, -2**31, -2**63],
        [255, 32767, 2**31 - 1, 2**63 - 1],
    ]
    parsed = parse_votable(_b2_votable(fields, rows))
    assert parsed[0] == {"a": 0, "b": -32768, "d": -2**31, "f": -2**63}
    assert parsed[1] == {"a": 255, "b": 32767, "d": 2**31 - 1, "f": 2**63 - 1}


def test_binary2_float_complex() -> None:
    fields = [
        ("f", "float", None),
        ("d", "double", None),
        ("fc", "floatComplex", None),
        ("dc", "doubleComplex", None),
    ]
    rows = [[1.5, 2.5, (1.0, 2.0), (3.0, 4.0)], [None, None, None, None]]
    parsed = parse_votable(_b2_votable(fields, rows))
    assert parsed[0]["f"] == pytest.approx(1.5)
    assert parsed[0]["d"] == 2.5
    assert parsed[0]["fc"] == complex(1.0, 2.0)
    assert parsed[0]["dc"] == complex(3.0, 4.0)
    assert parsed[1] == {"f": None, "d": None, "fc": None, "dc": None}


def test_binary2_boolean_and_bit() -> None:
    fields = [("flag", "boolean", None), ("b", "bit", None)]
    rows = [[True, True], [False, False], [None, True]]
    parsed = parse_votable(_b2_votable(fields, rows))
    assert parsed == [
        {"flag": True, "b": True},
        {"flag": False, "b": False},
        {"flag": None, "b": True},
    ]


def test_binary2_fixed_char_and_unicode() -> None:
    fields = [
        ("code", "char", "4"),
        ("name", "unicodeChar", "*"),
        ("uni", "unicodeChar", "3"),
    ]
    rows = [["ABCD", "caf\u00e9", "abc"], ["XY", None, "d\u00e9f"], [None, "\u4f60\u597d", None]]
    parsed = parse_votable(_b2_votable(fields, rows))
    assert parsed[0] == {"code": "ABCD", "name": "caf\u00e9", "uni": "abc"}
    assert parsed[1] == {"code": "XY", "name": None, "uni": "d\u00e9f"}
    assert parsed[2] == {"code": None, "name": "\u4f60\u597d", "uni": None}


def test_binary2_bitmap_padding_nine_cols() -> None:
    fields = [(f"c{i}", "int", None) for i in range(9)]
    rows = [[None] * 9, [1, 2, 3, 4, 5, 6, 7, 8, 9]]
    parsed = parse_votable(_b2_votable(fields, rows))
    assert parsed[0] == {f"c{i}": None for i in range(9)}
    assert parsed[1] == {f"c{i}": i + 1 for i in range(9)}


def test_binary2_zero_rows() -> None:
    assert parse_votable(_b2_votable([("id", "char", "*")], [])) == []


def test_binary2_direct_text_base64_attribute() -> None:
    # <BINARY2 base64="true">...text...</BINARY2> form (no STREAM child).
    fields = [("id", "char", "*"), ("n", "int", None)]
    parsed = parse_votable(_b2_votable(fields, [["src_9", 7]], stream=False))
    assert parsed == [{"id": "src_9", "n": 7}]


def test_binary2_and_tabledata_blocks_combine() -> None:
    fields = [("id", "char", "*"), ("n", "int", None)]
    fields_xml = '<FIELD name="id" datatype="char" arraysize="*"/><FIELD name="n" datatype="int"/>'
    tabledata = "<TABLEDATA><TR><TD>src_t</TD><TD>5</TD></TR></TABLEDATA>"
    b64 = base64.b64encode(_b2_payload(fields, [["src_b", 6]])).decode("ascii")
    binary2 = f'<BINARY2><STREAM encoding="base64">{b64}</STREAM></BINARY2>'
    xml = (
        '<?xml version="1.0"?>\n'
        '<VOTABLE version="1.3" xmlns="http://www.ivoa.net/xml/VOTable/v1.3">'
        "<RESOURCE><TABLE>" + fields_xml
        + f"<DATA>{tabledata}</DATA><DATA>{binary2}</DATA>"
        + "</TABLE></RESOURCE></VOTABLE>"
    ).encode("utf-8")
    assert parse_votable(xml) == [
        {"id": "src_t", "n": 5},
        {"id": "src_b", "n": 6},
    ]


def test_binary2_truncated_stream_raises() -> None:
    fields = [("id", "char", "*"), ("n", "int", None)]
    payload = _b2_payload(fields, [["src_1", 42]])[:-2]
    b64 = base64.b64encode(payload).decode("ascii")
    xml = _b2_xml_with_raw(
        '<FIELD name="id" datatype="char" arraysize="*"/><FIELD name="n" datatype="int"/>',
        f'<BINARY2><STREAM encoding="base64">{b64}</STREAM></BINARY2>',
    )
    with pytest.raises(TapError, match="truncated BINARY2"):
        parse_votable(xml)


def test_binary2_invalid_base64_raises() -> None:
    xml = _b2_xml_with_raw(
        '<FIELD name="id" datatype="char" arraysize="*"/>',
        '<BINARY2><STREAM encoding="base64">!!!not-base64!!!</STREAM></BINARY2>',
    )
    with pytest.raises(TapError, match="invalid base64"):
        parse_votable(xml)


def test_binary2_unknown_datatype_raises() -> None:
    xml = _b2_xml_with_raw(
        '<FIELD name="x" datatype="weirddt"/>',
        '<BINARY2><STREAM encoding="base64">AA==</STREAM></BINARY2>',
    )
    with pytest.raises(TapError, match="unsupported VOTable datatype"):
        parse_votable(xml)


def test_binary2_array_column_raises() -> None:
    xml = _b2_xml_with_raw(
        '<FIELD name="v" datatype="int" arraysize="3"/>',
        '<BINARY2><STREAM encoding="base64">AA==</STREAM></BINARY2>',
    )
    with pytest.raises(TapError, match="array columns are not supported"):
        parse_votable(xml)


def test_legacy_binary_still_raises() -> None:
    # Legacy BINARY (pre-1.3) stays a documented boundary: explicit failure
    # -> adapter QUERY_FAILED, never a silent zero (parent 3.2).
    xml = _b2_xml_with_raw(
        '<FIELD name="ra" datatype="double"/>',
        '<BINARY><STREAM encoding="base64">AAAAD9/+/w==</STREAM></BINARY>',
    )
    with pytest.raises(TapError, match="legacy BINARY"):
        parse_votable(xml)


def test_async_flow_submit_poll_fetch() -> None:
    votable = (FIXTURES / "gaia_match.votable").read_bytes()
    transport = ScriptedTransport([
        (200, {}, b"job-123"),          # submit -> plain-text job id
        (200, {}, b"EXECUTING"),        # poll 1
        (200, {}, b"COMPLETED"),        # poll 2
        (200, {}, votable),             # results
    ])
    clock = FakeClock()
    client = HttpClient(clock=clock, sleep=clock.sleep, opener=transport)
    tap = TapClient(client, clock=clock, sleep=clock.sleep)
    tap.set_endpoint("http://mock/tap")

    result = tap.async_query("SELECT source_id FROM gaiadr4.gaia_source")
    assert len(result.rows) == 2
    assert tap.last_job_id == "job-123"
    assert tap.last_adql == "SELECT source_id FROM gaiadr4.gaia_source"
    # 2-60 s poll backoff: one sleep of 2 s between the EXECUTING and COMPLETED polls
    assert clock.sleeps == [2.0]
    assert transport.calls[0]["url"].endswith("/async")
    assert transport.calls[-1]["url"].endswith("/async?jobid=job-123&phase=results")


def test_async_error_phase_raises() -> None:
    transport = ScriptedTransport([
        (200, {}, b"job-9"),
        (200, {}, b"ERROR"),
    ])
    clock = FakeClock()
    client = HttpClient(clock=clock, sleep=clock.sleep, opener=transport)
    tap = TapClient(client, clock=clock, sleep=clock.sleep)
    tap.set_endpoint("http://mock/tap")
    with pytest.raises(TapError, match="ERROR"):
        tap.async_query("SELECT 1")
    assert tap.last_job_id == "job-9"  # 3.3: a failed job retains its query + job id

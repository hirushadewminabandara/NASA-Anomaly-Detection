"""TAP client tests: ADQL form contract, VOTable parsing, async flow.

The sync path runs against the offline mock server (real urllib transport);
the async flow uses a scripted transport (submit -> poll -> fetch).
"""

from __future__ import annotations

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


def test_binary2_votable_raises_documented_boundary_error() -> None:
    # Tract 4 (BINARY2 documented boundary, scope note boundary 1): the parser
    # is TABLEDATA-only. A BINARY2/BINARY response must fail explicitly (-> the
    # adapter's QUERY_FAILED), never silently return zero rows (parent 3.2). The
    # blob is never decoded - the parser raises on detecting the data block.
    binary2 = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<VOTABLE version="1.4" xmlns="http://www.ivoa.net/xml/VOTable/v1.4">\n'
        b'  <RESOURCE type="results"><TABLE>\n'
        b'    <FIELD name="ra" datatype="double"/>\n'
        b'    <DATA><BINARY2 base64="true">AAAAD9/+/w==</BINARY2></DATA>\n'
        b'  </TABLE></RESOURCE>\n'
        b"</VOTABLE>\n"
    )
    with pytest.raises(TapError, match="TABLEDATA only"):
        parse_votable(binary2)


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

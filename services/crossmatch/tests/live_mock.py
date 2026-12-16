"""Mock TAP HTTP server for offline live-mode tests (AC6: no real network).

Serves scripted response plans (status, headers, body) from an ephemeral
port and records every request. The REAL urllib transport + HttpClient +
TapClient + live adapters run against it unmodified - no mocking of the
code under test, only of the network.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any


@dataclass
class MockResponse:
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    delay_s: float = 0.0  # for timeout tests (client timeout must be smaller)


class MockTapServer:
    """Context-managed mock TAP server.

    Usage::

        with MockTapServer([MockResponse(body=votable_bytes)]) as server:
            endpoint = server.endpoint  # http://127.0.0.1:<port>/tap
            ...
            server.requests  # recorded {"method", "path", "body"} dicts
    """

    def __init__(self, plan: list[MockResponse]) -> None:
        self._plan = list(plan)
        self.requests: list[dict[str, Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self, method: str) -> None:
                length = int(self.headers.get("content-length", 0) or 0)
                body = self.rfile.read(length) if length else b""
                outer.requests.append({"method": method, "path": self.path, "body": body})
                resp = outer._plan.pop(0) if outer._plan else MockResponse(status=500, body=b"no scripted response")
                if resp.delay_s:
                    time.sleep(resp.delay_s)
                self.send_response(resp.status)
                for key, value in resp.headers.items():
                    self.send_header(key, value)
                self.send_header("content-length", str(len(resp.body)))
                self.end_headers()
                self.wfile.write(resp.body)

            def do_GET(self) -> None:  # noqa: N802
                self._handle("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._handle("POST")

            def log_message(self, format: str, *args: Any) -> None:  # silence request logs
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> "MockTapServer":
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    @property
    def endpoint(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/tap"

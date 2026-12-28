"""Independent default-OFF invite-only Vercel preview trial. No secrets in responses."""
from __future__ import annotations

import json
import sys
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Mapping

ROOT = str(Path(__file__).resolve().parent.parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bolobetter.judge_trial import MAX_BODY, MAX_REQUEST_SECONDS, TrialConfig, TrialError, run_trial, status_payload
from bolobetter.judge_trial import TrialLedger

HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache",
           "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
           "Referrer-Policy": "no-referrer"}


def dispatch_get(*, headers, environ=None, ledger_factory=TrialLedger):
    return 200, HEADERS, status_payload(TrialConfig.from_env(environ), headers, ledger_factory=ledger_factory)


def dispatch_post(*, headers, body, environ=None, ledger_factory=TrialLedger,
                  client_factory=None, clock=time.monotonic, deadline=None):
    try:
        payload = run_trial(TrialConfig.from_env(environ), headers, body, ledger_factory=ledger_factory,
                            client_factory=client_factory, clock=clock, deadline=deadline)
        return 200, HEADERS, payload
    except TrialError as exc:
        return exc.status, HEADERS, exc.payload()
    except Exception:
        return 503, HEADERS, {"status": "rejected", "code": "unavailable",
                             "message": "Trial could not be safely completed. Do not retry."}


class handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Do not log payloads, request source, or errors containing secrets.
        return

    def _send(self, result):
        status, headers, payload = result
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def _request_headers(self):
        # Header dictionary normalization must not silently accept duplicate
        # Host, Origin, content type or trusted-client-IP fields.
        headers = {}
        for name, value in self.headers.items():
            key = name.lower()
            headers[key] = value if key not in headers else ""
        return headers

    def do_GET(self):
        self._send(dispatch_get(headers=self._request_headers()))

    def do_POST(self):
        deadline = time.monotonic()+MAX_REQUEST_SECONDS
        config = TrialConfig.from_env()
        if not config.enabled or not config.ready:
            self._send(dispatch_post(headers=self._request_headers(), body=b"", deadline=deadline))
            return
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or self.headers.get("Transfer-Encoding"):
            self._send((400, HEADERS, {"status":"rejected","code":"invalid_length","message":"One Content-Length is required."}))
            return
        try:
            size = int(lengths[0])
            if size < 1 or size > MAX_BODY:
                raise ValueError()
        except ValueError:
            self._send((413, HEADERS, {"status":"rejected","code":"body_limit","message":"Trial request exceeds the permitted size."}))
            return
        try:
            self.connection.settimeout(3.0)
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError()
        except Exception:
            self._send((400, HEADERS, {"status":"rejected","code":"invalid_body","message":"Incomplete request."}))
            return
        self._send(dispatch_post(headers=self._request_headers(), body=body, deadline=deadline))

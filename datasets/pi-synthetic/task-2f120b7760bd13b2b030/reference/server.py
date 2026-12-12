#!/usr/bin/env python3
"""Local cost-alert service.

Usage:
    PORT=8080 python server.py

Endpoints:
    GET  /health   -> 200 {"status":"ok"}
    POST /alerts   -> evaluates a cost increase against a threshold

No cloud credentials, no network calls, no third-party packages: this is
stdlib-only and binds to 127.0.0.1 so it is unreachable from other machines.
"""

from __future__ import annotations

import json
import math
import os
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"  # loopback only, never 0.0.0.0
MAX_BODY_BYTES = 64 * 1024
MAX_COST = 1e15
MAX_PERCENT = 1e9
ROUND_TO = 4          # cost fields
ROUND_PERCENT = 2     # percent fields: 3 -> 5 is 66.67, not 66.6667


class ValidationError(ValueError):
    """Raised when a request body fails validation."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


# --------------------------------------------------------------------------
# validation helpers
# --------------------------------------------------------------------------


def require_object(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ValidationError("body", "request body must be a JSON object")
    return payload


def _as_number(value: object, field: str) -> float:
    # bool is a subclass of int; True must not be accepted as a cost.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(field, f"'{field}' must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValidationError(field, f"'{field}' must be a finite number")
    return number


def get_account(body: dict) -> str:
    value = body.get("account")
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("account", "'account' must be a non-empty string")
    return value.strip()


def get_cost(body: dict, field: str) -> float:
    if field not in body:
        raise ValidationError(field, f"'{field}' is required")
    number = _as_number(body[field], field)
    if number < 0:
        raise ValidationError(field, f"'{field}' must be >= 0")
    if number > MAX_COST:
        raise ValidationError(field, f"'{field}' is unrealistically large")
    return number


def get_threshold(body: dict) -> float:
    if "threshold_percent" not in body:
        raise ValidationError(
            "threshold_percent", "'threshold_percent' is required"
        )
    number = _as_number(body["threshold_percent"], "threshold_percent")
    # 0 is valid: it means "alert on any non-negative increase".
    if number < 0:
        raise ValidationError(
            "threshold_percent", "'threshold_percent' must be >= 0"
        )
    if number > MAX_PERCENT:
        raise ValidationError(
            "threshold_percent", "'threshold_percent' is unrealistically large"
        )
    return number


def get_currency(body: dict) -> str:
    value = body.get("currency", "USD")
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("currency", "'currency' must be a non-empty string")
    currency = value.strip().upper()  # trim surrounding spaces, force uppercase
    if not (2 <= len(currency) <= 8) or not currency.isalpha():
        raise ValidationError(
            "currency", "'currency' must be 2-8 letters, e.g. 'USD'"
        )
    return currency


# --------------------------------------------------------------------------
# core logic
# --------------------------------------------------------------------------


def evaluate_alert(body: dict) -> dict:
    """Compare a cost increase against a fixed percentage threshold.

    This is a *threshold check*, not statistical anomaly detection. There is
    one baseline and one current value, so the only question is whether the
    increase is at or above the caller-supplied threshold.
    """
    account = get_account(body)
    baseline = get_cost(body, "baseline_cost")
    current = get_cost(body, "current_cost")
    threshold = get_threshold(body)
    currency = get_currency(body)

    if baseline == 0:
        if current == 0:
            # Nothing spent, nothing changed: a clean zero, never an alert.
            increase_percent = 0.0
            is_anomaly = False
        else:
            # Percentage change from a zero baseline is undefined, so there
            # is no percentage to compare against the threshold. Any real
            # spend from nothing is flagged.
            increase_percent = None
            is_anomaly = True
    else:
        # Compare full precision, then round only for display: 80 -> 101.23592
        # is 26.5449% against a 26.542% threshold, so it is an anomaly even
        # though the rounded figure shown (26.54) looks like it is below.
        increase_raw = (current - baseline) / baseline * 100.0
        # Equal to the threshold counts as an alert; a drop is always below.
        is_anomaly = increase_raw >= threshold
        increase_percent = round(increase_raw, ROUND_PERCENT)

    return {
        "account": account,
        "currency": currency,
        "baseline_cost": round(baseline, ROUND_TO),
        "current_cost": round(current, ROUND_TO),
        "increase_percent": increase_percent,
        "threshold_percent": round(threshold, ROUND_PERCENT),
        "is_anomaly": is_anomaly,
        "status": "alert" if is_anomaly else "ok",
    }


# --------------------------------------------------------------------------
# HTTP layer
# --------------------------------------------------------------------------


class CostAlertHandler(BaseHTTPRequestHandler):
    server_version = "cost-alert/1.0"
    protocol_version = "HTTP/1.1"
    # Set once the request body has been read, so error paths know whether
    # they still need to drain it (see _drain_body).
    _body_consumed = False

    def _drain_body(self) -> None:
        """Consume an unread request body so keep-alive stays in sync.

        If we answer without reading the body, the leftover bytes are parsed
        as the next request on the same connection, and everything after it
        fails. Bodies we refuse to buffer cannot be drained politely, so the
        connection is closed in that case instead.
        """
        if self._body_consumed:
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.close_connection = True
            return
        if length <= 0:
            self._body_consumed = True
            return
        if length > MAX_BODY_BYTES:
            self.close_connection = True  # refuse to buffer it
            return
        try:
            self.rfile.read(length)
        except OSError:
            self.close_connection = True
        else:
            self._body_consumed = True

    def send_error(self, code, message=None, explain=None) -> None:
        """Replace the stdlib's HTML error page with the JSON error shape.

        BaseHTTPRequestHandler calls this for unsupported methods (PUT, DELETE)
        and for internal failures, so every error the service can emit is JSON
        carrying a Content-Type: application/json header.
        """
        self._body_consumed = False  # send_error may fire before any read
        detail = message or self.responses.get(code, ("error", ""))[0]
        self._send_error_json(
            HTTPStatus(code) if 100 <= code < 600 else HTTPStatus.BAD_REQUEST,
            str(detail),
        )

    def _send_json(self, status: HTTPStatus, payload: dict) -> None:
        # Compact separators keep /health byte-identical to {"status":"ok"}.
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            # Say so explicitly when a body could not be drained: the socket
            # really is about to close and clients must not reuse it.
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(
        self, status: HTTPStatus, message: str, field: str | None = None
    ) -> None:
        # Drain first: any unread body must be consumed before we respond, or
        # the leftover bytes are parsed as the next request on this connection.
        self._drain_body()
        payload: dict = {"error": message}
        if field:
            payload["field"] = field
        self._send_json(status, payload)

    def _read_json_body(self) -> object:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ValidationError("body", "Content-Length header is required")
        try:
            length = int(raw_length)
        except ValueError:
            raise ValidationError("body", "Content-Length must be an integer")
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValidationError(
                "body", f"request body must be 0-{MAX_BODY_BYTES} bytes"
            )
        raw = self.rfile.read(length) if length else b""
        self._body_consumed = True
        if not raw:
            raise ValidationError("body", "request body is empty")
        try:
            return json.loads(raw.decode("utf-8"))
        except UnicodeDecodeError:
            raise ValidationError("body", "request body must be UTF-8")
        except json.JSONDecodeError as exc:
            raise ValidationError("body", f"invalid JSON: {exc.msg}")

    # -- routes --

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path == "/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
        else:
            self._send_error_json(
                HTTPStatus.NOT_FOUND, f"unknown path: {self.path}"
            )

    def do_POST(self) -> None:  # noqa: N802 (http.server API)
        path = self.path.split("?", 1)[0].rstrip("/") or "/"
        if path != "/alerts":
            self._send_error_json(
                HTTPStatus.NOT_FOUND, f"unknown path: {self.path}"
            )
            return
        try:
            payload = require_object(self._read_json_body())
            result = evaluate_alert(payload)
        except ValidationError as exc:
            self._send_error_json(
                HTTPStatus.BAD_REQUEST, exc.message, exc.field
            )
            return
        self._send_json(HTTPStatus.OK, result)

    def log_message(self, fmt: str, *args: object) -> None:
        sys.stderr.write(
            "%s - %s\n" % (self.address_string(), fmt % args)
        )


def read_port() -> int:
    raw = os.environ.get("PORT")
    if raw is None or not raw.strip():
        sys.stderr.write(
            "error: set the PORT environment variable, e.g. "
            "'PORT=8080 python server.py'\n"
        )
        raise SystemExit(2)
    try:
        port = int(raw)
    except ValueError:
        sys.stderr.write(f"error: PORT must be an integer, got {raw!r}\n")
        raise SystemExit(2)
    if not 0 <= port <= 65535:
        sys.stderr.write(f"error: PORT must be 0-65535, got {port}\n")
        raise SystemExit(2)
    return port


def main() -> None:
    port = read_port()
    server = ThreadingHTTPServer((HOST, port), CostAlertHandler)
    bound_port = server.server_address[1]
    print(
        f"cost-alert listening on http://{HOST}:{bound_port} "
        f"(loopback only; try PORT=0 for a random free port)",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

import json
import os
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"

# Log entries in insertion order.
LOGS = []
LOGS_LOCK = threading.Lock()

JSON_CT = "application/json"

# Field limits.
MAX_GUEST = 100
MAX_PASSWORD = 200
MAX_DEVICE = 100

ERROR_INVALID_JSON = "invalid JSON"
ERROR_CREDENTIALS = "guest and password must be non-empty strings"
ERROR_GUEST_TOO_LONG = "guest is too long"
ERROR_PASSWORD_TOO_LONG = "password is too long"
ERROR_DEVICE_TOO_LONG = "device is too long"
ERROR_DEVICE_TYPE = "device must be a string"


def is_non_blank_str(value):
    return isinstance(value, str) and value.strip() != ""


def utc_now_iso():
    """ISO-8601 UTC timestamp, e.g. 2024-05-01T12:30:00.123456Z"""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Handler(BaseHTTPRequestHandler):
    server_version = "app/1.0"

    # ---- helpers ----

    def _send_json(self, status, payload):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", JSON_CT)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        """Return the parsed JSON object, or None if the body is unusable.

        Anything that is not a well-formed JSON *object* is treated as invalid
        JSON here: broken syntax, wrong content type, empty body, or a valid
        JSON value of the wrong shape (array, string, number, null).
        """
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        raw = self.rfile.read(length) if length > 0 else b""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        return payload

    # ---- routes ----

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
        elif self.path == "/api/logs":
            with LOGS_LOCK:
                logs = list(LOGS)
            self._send_json(200, {"logs": logs})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/api/logs":
            payload = self._read_json_body()
            if payload is None:
                self._send_json(400, {"error": ERROR_INVALID_JSON})
                return

            guest = payload.get("guest")
            password = payload.get("password")
            device = payload.get("device")

            # Missing, blank, or non-text guest/password share one message.
            if not is_non_blank_str(guest) or not is_non_blank_str(password):
                self._send_json(400, {"error": ERROR_CREDENTIALS})
                return

            if len(guest) > MAX_GUEST:
                self._send_json(400, {"error": ERROR_GUEST_TOO_LONG})
                return
            if len(password) > MAX_PASSWORD:
                self._send_json(400, {"error": ERROR_PASSWORD_TOO_LONG})
                return

            if "device" not in payload:
                device = "unknown"
            elif not isinstance(device, str):
                self._send_json(400, {"error": ERROR_DEVICE_TYPE})
                return
            elif len(device) > MAX_DEVICE:
                self._send_json(400, {"error": ERROR_DEVICE_TOO_LONG})
                return

            entry = {
                "guest": guest,
                "password": password,
                "device": device,
                "logged_at": utc_now_iso(),
            }
            with LOGS_LOCK:
                LOGS.append(entry)
            self._send_json(201, entry)
        else:
            self._send_json(404, {"error": "not found"})

    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args))


def main():
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((HOST, port), Handler)
    print(f"Serving on http://{HOST}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

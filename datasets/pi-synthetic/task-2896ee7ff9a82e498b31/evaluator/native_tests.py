import contextlib

import datetime as dt

import hashlib

import http.client

import json

import os

from pathlib import Path

import socket

import subprocess

import time

WORK = Path(os.environ["CASE_WORK"])

OBSERVATIONS = WORK / "observations.jsonl"

def observe(row):
    row["test"] = os.environ.get("PYTEST_CURRENT_TEST", "")
    with OBSERVATIONS.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")

@contextlib.contextmanager
def log_server():
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    env = dict(os.environ, PORT=str(port))
    stdout = (WORK / "server.stdout").open("wb")
    stderr = (WORK / "server.stderr").open("wb")
    process = subprocess.Popen(["python", "app.py"], cwd=WORK, env=env, stdout=stdout, stderr=stderr)

    def request(method, path, value=None, raw=None):
        body = raw if raw is not None else (json.dumps(value).encode() if value is not None else None)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            conn.request(method, path, body=body, headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            data = response.read()
            observe({"http": {"method": method, "path": path, "port": port, "status": response.status,
                              "request_body": None if body is None else body.decode(errors="replace"),
                              "body": data.decode(), "body_sha256": hashlib.sha256(data).hexdigest(),
                              "content_type": response.getheader("Content-Type")}})
            return response.status, json.loads(data)
        finally:
            conn.close()
    try:
        for attempt in range(60):
            if process.poll() is not None:
                raise AssertionError("server exited before readiness")
            try:
                if request("GET", "/health")[0] == 200:
                    break
            except OSError:
                time.sleep(0.05)
        else:
            raise AssertionError("server not responsive")
        sockets = Path("/proc/net/tcp").read_text().splitlines()[1:]
        listeners = [r.split()[1] for r in sockets if r.split()[3] == "0A" and r.split()[1].endswith(":" + format(port, "04X"))]
        observe({"server": {"argv": ["python", "app.py"], "PORT": port, "pid": process.pid, "listeners": listeners}})
        assert listeners == ["0100007F:" + format(port, "04X")]
        yield request
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        stdout.close()
        stderr.close()
        observe({"server_exit": {"pid": process.pid, "exit_code": process.returncode,
                                "stdout": (WORK / "server.stdout").read_text(),
                                "stderr": (WORK / "server.stderr").read_text()}})

class TestLogs:
    def test_health_initial_and_post_order(self):
        with log_server() as request:
            assert request("GET", "/health") == (200, {"status": "ok"})
            assert request("GET", "/api/logs") == (200, {"logs": []})
            entries = []
            for data in [{"guest": "A", "password": "synthetic-fixture-only"}, {"guest": "B", "password": "another-fixture", "device": "Tablet"}]:
                before = dt.datetime.now(dt.timezone.utc)
                status, value = request("POST", "/api/logs", data)
                after = dt.datetime.now(dt.timezone.utc)
                assert status == 201 and set(value) == {"guest", "password", "device", "logged_at"}
                assert value["guest"] == data["guest"] and value["password"] == data["password"]
                assert value["device"] == data.get("device", "unknown")
                assert value["logged_at"].endswith("Z")
                from logged_at_interval import logged_at_interval
                earliest, latest = logged_at_interval(value["logged_at"])
                assert earliest <= after and latest >= before
                entries.append(value)
            assert request("GET", "/api/logs") == (200, {"logs": entries})

    def test_missing_blank_nontext_credentials(self):
        with log_server() as request:
            for key in ["guest", "password"]:
                for value in ["", " \t", None, 3, False, []]:
                    data = {"guest": "A", "password": "fixture-only", key: value}
                    assert request("POST", "/api/logs", data) == (400, {"error": "guest and password must be non-empty strings"})
                data = {"guest": "A", "password": "fixture-only"}
                del data[key]
                assert request("POST", "/api/logs", data) == (400, {"error": "guest and password must be non-empty strings"})
            assert request("GET", "/api/logs") == (200, {"logs": []})

    def test_exact_length_boundaries(self):
        with log_server() as request:
            limits = {"guest": 100, "password": 200, "device": 100}
            valid = {key: "x" * limit for key, limit in limits.items()}
            assert request("POST", "/api/logs", valid)[0] == 201
            for key, limit in limits.items():
                assert request("POST", "/api/logs", {**valid, key: "x" * (limit + 1)}) == (400, {"error": key + " is too long"})
            assert len(request("GET", "/api/logs")[1]["logs"]) == 1

    def test_bad_json_and_device_type(self):
        with log_server() as request:
            for raw in [b"{", b"", b"[]", b"null", b'"text"', b"12", b"\xff"]:
                assert request("POST", "/api/logs", raw=raw) == (400, {"error": "invalid JSON"})
            for device in [False, 1, [], {}, None]:
                assert request("POST", "/api/logs", {"guest": "A", "password": "fixture-only", "device": device})[0] == 400
            assert request("GET", "/api/logs") == (200, {"logs": []})


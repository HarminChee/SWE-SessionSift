import contextlib

import hashlib

import http.client

import json

import os

from pathlib import Path

import socket

import subprocess

import time

WORK = Path(os.environ["CASE_WORK"])

def observe(row):
    row["test"] = os.environ.get("PYTEST_CURRENT_TEST", "")
    with (WORK / "observations.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")

@contextlib.contextmanager
def alert_server():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (WORK / "server.stdout").open("wb") as out, (WORK / "server.stderr").open("wb") as err:
        process = subprocess.Popen(["python", "server.py"], cwd=WORK, env=dict(os.environ, PORT=str(port)),
                                   stdout=out, stderr=err)
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise AssertionError((WORK / "server.stderr").read_text())
                try:
                    status, headers, body = http_call(port, "GET", "/health")
                    if status == 200:
                        break
                except OSError:
                    pass
                time.sleep(0.03)
            else:
                raise AssertionError("server did not become responsive")
            listeners = [line.split()[1] for line in Path("/proc/net/tcp").read_text().splitlines()[1:]
                         if line.split()[3] == "0A" and line.split()[1].endswith(":" + format(port, "04X"))]
            observe({"server": {"argv": ["python", "server.py"], "PORT": port,
                                "pid": process.pid, "listeners": listeners}})
            assert listeners == ["0100007F:" + format(port, "04X")]
            yield port
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)
            observe({"server_closed": {"pid": process.pid, "exit_code": process.returncode}})

def http_call(port, method, path, payload=None, raw=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    body = raw if raw is not None else (None if payload is None else json.dumps(payload).encode())
    try:
        connection.request(method, path, body=body, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        result = (response.status, {name.lower(): value for name, value in response.getheaders()}, response.read())
    finally:
        connection.close()
    observe({"http": {"method": method, "path": path, "status": result[0], "headers": result[1],
                      "body": result[2].decode(), "body_sha256": hashlib.sha256(result[2]).hexdigest()}})
    return result

class TestAlerts:
    def test_real_listener_health_example_and_currency(self):
        with alert_server() as port:
            status, headers, body = http_call(port, "GET", "/health")
            assert status == 200 and json.loads(body) == {"status": "ok"}
            assert headers["content-type"].split(";", 1)[0].strip().lower() == "application/json"
            source = {"account": "acme-prod", "baseline_cost": 100, "current_cost": 135, "threshold_percent": 25, "currency": " usd "}
            status, headers, body = http_call(port, "POST", "/alerts", source)
            value = json.loads(body)
            assert status == 200
            assert value == {"account": "acme-prod", "currency": "USD", "baseline_cost": 100, "current_cost": 135,
                             "increase_percent": 35, "threshold_percent": 25, "is_anomaly": True, "status": "alert"}
            del source["currency"]
            assert json.loads(http_call(port, "POST", "/alerts", source)[2])["currency"] == "USD"

    def test_decreases_equal_threshold_zero_baselines_and_raw_rounding(self):
        with alert_server() as port:
            cases = [(100, 90, 0, -10, False), (100, 125, 25, 25, True),
                     (0, 0, 0, 0.0, False), (0, 10, 999, None, True),
                     (3, 5, 70, 66.67, False), (80, 101.23592, 26.542, 26.54, True)]
            for baseline, current, threshold, increase, anomaly in cases:
                status, _, body = http_call(port, "POST", "/alerts", {"account": "A", "baseline_cost": baseline,
                                            "current_cost": current, "threshold_percent": threshold})
                value = json.loads(body)
                assert status == 200 and value["increase_percent"] == increase
                assert value["is_anomaly"] is anomaly
                assert value["status"] == ("alert" if anomaly else "ok")
                assert set(value) == {"account", "currency", "baseline_cost", "current_cost", "increase_percent",
                                      "threshold_percent", "is_anomaly", "status"}

    def test_error_shapes_content_type_and_survival(self):
        with alert_server() as port:
            for method, path, raw, expected in [("POST", "/alerts", b"{bad", 400),
                                               ("POST", "/alerts", b"[]", 400),
                                               ("GET", "/unknown", None, 404),
                                               ("POST", "/unknown", b"{}", 404)]:
                status, headers, body = http_call(port, method, path, raw=raw)
                assert status == expected and "error" in json.loads(body)
                assert headers["content-type"].split(";", 1)[0].strip().lower() == "application/json"
            assert http_call(port, "GET", "/health")[0] == 200


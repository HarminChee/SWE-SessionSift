import hashlib

import http.client

import json

import os

from pathlib import Path

import socket

import subprocess

import time

import traceback

SPEC = json.loads(Path(os.environ["CASE_SPEC"]).read_bytes())

WORK = Path(os.environ["CASE_WORK"])

RESULTS, OBSERVATIONS = [], []

ASSERTIONS = 0

def eq(actual, expected):
    global ASSERTIONS
    ASSERTIONS += 1
    assert actual == expected, (actual, expected)
    from json_boolean_kinds import same_boolean_kinds
    assert same_boolean_kinds(actual, expected), "JSON booleans and numbers must remain distinct"

def check(name, fn):
    before = ASSERTIONS
    try:
        fn()
        RESULTS.append({"id": SPEC["checker"] + "-" + name, "passed": True, "assertions": ASSERTIONS - before})
    except Exception:
        RESULTS.append({"id": SPEC["checker"] + "-" + name, "passed": False,
                        "assertions": ASSERTIONS - before, "error": traceback.format_exc()[-5500:]})

PLAYERS = [
    {"id": 1, "name": "Ava Brooks", "position": "QB", "team": "BRS", "fantasyPoints": 88, "consistency": 4, "age": 26, "drafted": False},
    {"id": 2, "name": "Marco Ruiz", "position": "WR", "team": "RVR", "fantasyPoints": 84, "consistency": 3, "age": 24, "drafted": False},
    {"id": 3, "name": "Jalen Reed", "position": "RB", "team": "JDS", "fantasyPoints": 81, "consistency": 5, "age": 27, "drafted": False},
    {"id": 4, "name": "Theo Grant", "position": "WR", "team": "TGB", "fantasyPoints": 78, "consistency": 5, "age": 29, "drafted": False},
    {"id": 5, "name": "Eli Stone", "position": "QB", "team": "EST", "fantasyPoints": 80, "consistency": 5, "age": 22, "drafted": False},
    {"id": 6, "name": "Noah Kim", "position": "WR", "team": "NKM", "fantasyPoints": 77, "consistency": 2, "age": 30, "drafted": False},
    {"id": 7, "name": "Luca Hayes", "position": "RB", "team": "LHY", "fantasyPoints": 79, "consistency": 3, "age": 21, "drafted": False},
    {"id": 8, "name": "Zane Cole", "position": "TE", "team": "ZCT", "fantasyPoints": 68, "consistency": 4, "age": 25, "drafted": True},
]

def players():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    log_out = (WORK / "server-stdout.log").open("xb")
    log_err = (WORK / "server-stderr.log").open("xb")
    proc = subprocess.Popen(["node", "server.js"], cwd=WORK, env={**os.environ, "PORT": str(port)},
                            stdout=log_out, stderr=log_err)

    def request(method="GET", route="/health", body=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request(method, route, body=data, headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            payload = response.read()
            content_type = response.getheader("Content-Type")
            OBSERVATIONS.append({"http": {"method": method, "path": route, "request_bytes": 0 if data is None else len(data),
                                          "request_sha256": hashlib.sha256(data or b"").hexdigest(),
                                          "status": response.status, "content_type": content_type,
                                          "body": payload.decode(), "body_sha256": hashlib.sha256(payload).hexdigest()}})
            from email.message import EmailMessage
            assert isinstance(content_type, str) and content_type.strip()
            media = EmailMessage()
            media["Content-Type"] = content_type
            assert not media["Content-Type"].defects
            eq(media.get_content_type(), "application/json")
            eq(media.get_content_charset(), "utf-8")
            return response.status, json.loads(payload)
        finally:
            conn.close()

    def err(body=None, raw=None, status=400, code="invalid_request", method="POST", route="/api/recommendations"):
        got_status, got = request(method, route, body, raw)
        eq(got_status, status)
        eq(set(got), {"error"})
        eq(set(got["error"]), {"code", "message"})
        eq(got["error"]["code"], code)
        assert isinstance(got["error"]["message"], str) and got["error"]["message"].strip()

    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise AssertionError("service terminated before ready")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.2):
                    break
            except OSError:
                time.sleep(.05)
        else:
            raise AssertionError("service not responsive")

        def configuration():
            package = json.loads(Path("package.json").read_bytes())
            eq(package, {"scripts": {"start": "node server.js"}, "dependencies": {}})
            listening = [line.split()[1] for line in Path("/proc/net/tcp").read_text().splitlines()[1:]
                         if line.split()[3] == "0A" and int(line.split()[1].split(":")[1], 16) == port]
            eq(listening, ["0100007F:" + format(port, "04X")])
        check("package-and-loopback", configuration)
        check("health-and-exact-catalog", lambda: [eq(request(), (200, {"status": "ok"})),
                                                  eq(request(route="/api/players"), (200, {"players": PLAYERS, "count": 8}))])

        def rankings():
            for strategy, expected in {
                "balanced": [[1, 88], [2, 84], [3, 81], [5, 80], [7, 79]],
                "safe": [[1, 96], [3, 91], [2, 90], [5, 90], [4, 88]],
                "upside": [[1, 88], [2, 85], [5, 83], [7, 83], [3, 81]],
            }.items():
                status, got = request("POST", "/api/recommendations", {"availableIds": list(range(1, 8)), "strategy": strategy, "limit": 5})
                eq(status, 200)
                eq(set(got), {"strategy", "recommendations", "count"})
                eq([got["strategy"], got["count"]], [strategy, 5])
                eq([[r["id"], r["score"]] for r in got["recommendations"]], expected)
                for r in got["recommendations"]:
                    eq(set(r), {"id", "name", "position", "team", "fantasyPoints", "score"})
                    original = PLAYERS[r["id"] - 1]
                    eq({k: r[k] for k in r if k != "score"}, {k: original[k] for k in r if k != "score"})
        check("strategy-formulas-and-ties", rankings)

        def eligible():
            for data, strategy, ids in [
                ({"availableIds": [2, 2, 8, 999, 3]}, "balanced", [2, 3]),
                ({"availableIds": [8, 8, -999, 999], "strategy": "safe"}, "safe", []),
                ({"availableIds": []}, "balanced", []),
                ({"availableIds": [2, 3], "limit": 5}, "balanced", [2, 3]),
                ({"availableIds": list(range(1, 9))}, "balanced", [1, 2, 3]),
                ({"availableIds": [2, 3], "limit": 1}, "balanced", [2]),
            ]:
                status, got = request("POST", "/api/recommendations", data)
                eq(status, 200)
                eq(got["strategy"], strategy)
                eq(got["count"], len(ids))
                eq([r["id"] for r in got["recommendations"]], ids)
        check("eligibility-defaults-and-empty", eligible)

        def invalid():
            for value in [None, [], "x", 1, True, {}, {"availableIds": None}, {"availableIds": "1"},
                          {"availableIds": [1.5]}, {"availableIds": ["1"]}, {"availableIds": [True]},
                          {"availableIds": [None]}]:
                err(raw=json.dumps(value).encode())
            for value in ["SAFE", "", None, 1, False]:
                err({"availableIds": [1], "strategy": value})
            for value in [0, 6, 1.5, "3", None, True]:
                err({"availableIds": [1], "limit": value})
        check("invalid-requests", invalid)

        def sizes_routes():
            for raw in [b"{", b""]:
                err(raw=raw, code="invalid_json")
            base = b'{"availableIds":[],"padding":""}'
            good = b'{"availableIds":[],"padding":"' + b"x" * (65536 - len(base)) + b'"}'
            eq(len(good), 65536)
            eq(request("POST", "/api/recommendations", raw=good)[0], 200)
            err(raw=good + b" ", status=413, code="payload_too_large")
            unicode_large = ('{"availableIds":[],"padding":"' + "é" * 32768 + '"}').encode()
            err(raw=unicode_large, status=413, code="payload_too_large")
            for method, route in [("GET", "/unknown"), ("POST", "/health"), ("DELETE", "/api/players"), ("GET", "/api/recommendations")]:
                err(method=method, route=route, status=404, code="route_not_found")
        check("body-limit-and-routing", sizes_routes)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        log_out.close()
        log_err.close()
        OBSERVATIONS.append({"argv": ["node", "server.js"], "pid": proc.pid, "PORT": str(port),
                             "exit_code": proc.returncode, "terminated_owned_service": True,
                             "stdout": Path("server-stdout.log").read_text(), "stderr": Path("server-stderr.log").read_text()})


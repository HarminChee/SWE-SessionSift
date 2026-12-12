"""Trusted host predicates over untrusted native return values, never checker exit alone."""

from __future__ import annotations

import base64
import re
import uuid

from . import assets
from .contracts import (
    ContractError,
    InfrastructureError,
    Record,
    array,
    byte_digest,
    canonical,
    fields,
    loads,
    obj,
    require,
    text,
)
from .evaluators import Evaluator, FileAssertions, decision
from .recovery import checked_draft
from .runtime import Docker

OBSERVER = """import importlib
import json
import os
import sys

request = json.loads(sys.argv[1])
sys.argv = [request["module"]]
output = os.fdopen(os.dup(1), "wb")
os.dup2(2, 1)
sys.path.insert(0, os.getcwd())
module = importlib.import_module(request["module"])
value = getattr(module, request["function"])(*request["args"], **request["kwargs"])
reply = {"input_id": request["input_id"], "value": value}
output.write(json.dumps(reply, ensure_ascii=True, allow_nan=False).encode("ascii"))
output.flush()
output.close()
"""


def validate_config(body: Record) -> Record:
    config = fields(body["evaluator"]["config"], ("image", "timeout", "checks"))
    require(
        set(obj(config["checks"])) == {row["id"] for row in body["criteria"]},
        "Behavior checks must cover every criterion",
    )
    for check in config["checks"].values():
        obj(check, ("kind",))
        if check["kind"] == "python-call":
            fields(check, ("kind", "module", "function", "probes"))
            require(
                bool(re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", text(check["module"]))),
                "Invalid module name",
            )
            require(text(check["function"]).isidentifier(), "Invalid function name")
            probes = array(check["probes"])
            require(len(probes) <= 128, "Behavior profile permits at most 128 probes per criterion")
            for probe in probes:
                fields(probe, ("args", "kwargs", "expected"))
                array(probe["args"], empty=True)
                obj(probe["kwargs"])
        else:
            require(check["kind"] == "file", "Unknown native behavior check")
            fields(check, ("kind", "path", "operation", "value"))
            assets.relative_path(check["path"])
    return config


def returned_value(execution: Record, request: Record, expected) -> bool:
    if execution["exit_code"] != 0:
        return False
    try:
        value = loads(execution["stdout"])
        fields(value, ("input_id", "value"))
    except ContractError:
        return False
    return value["input_id"] == request["input_id"] and canonical(value["value"]) == canonical(
        expected
    )


def file_decision(key: str, check: Record, submitted: Record) -> Record:
    return FileAssertions().evaluate(
        {
            "criterion_ids": [key],
            "submission": submitted,
            "config": {
                "checks": {key: {name: check[name] for name in ("path", "operation", "value")}}
            },
        }
    )["criteria"][key]


class PythonBehavior(Evaluator):
    evaluator_id = "builtin/python-behavior-v1"

    def __init__(self, *, wsl_distro: str | None = None):
        self.wsl_distro = wsl_distro

    def preflight(self, draft: Record) -> None:
        super().preflight(draft)
        config = validate_config(checked_draft(draft))
        Docker(config["image"], timeout=config["timeout"], wsl_distro=self.wsl_distro).available()

    def evaluate(self, context: Record) -> Record:
        config = context["config"]
        runtime = Docker(config["image"], timeout=config["timeout"], wsl_distro=self.wsl_distro)
        criteria = {}
        records = {}
        for key, check in config["checks"].items():
            if check["kind"] == "file":
                criteria[key] = file_decision(key, check, context["submission"])
                records[key] = {"kind": "file"}
                continue
            rows = []
            passed = True
            for probe in check["probes"]:
                request = {
                    "input_id": uuid.uuid4().hex,
                    "module": check["module"],
                    "function": check["function"],
                    "args": probe["args"],
                    "kwargs": probe["kwargs"],
                }
                argv = [
                    "python3",
                    "-I",
                    "-B",
                    "/observer/call.py",
                    canonical(request).decode("ascii"),
                ]
                try:
                    execution, _ = runtime.run_snapshot(
                        argv,
                        context["submission"]["files"],
                        observer_files={"call.py": assets.blob(OBSERVER)},
                    )
                except InfrastructureError as error:
                    raise InfrastructureError(
                        str(error),
                        {
                            "completed_checks": records,
                            "partial_probes": rows,
                            "failing_criterion": key,
                            "runtime_evidence": error.evidence,
                        },
                    ) from error
                rows.append({"request": request, "execution": execution})
                passed = passed and returned_value(execution, request, probe["expected"])
                if not passed:
                    break
            records[key] = {"kind": "python-call", "probes": rows}
            criteria[key] = decision(
                passed, "Host compared actual native return data with the frozen target"
            )
        return {
            "criteria": criteria,
            "details": {"behavior_profile": "python-behavior/v1", "checks": records},
        }


def verify_observation(
    execution: Record, request: Record, config: Record, submitted: Record
) -> None:
    require(
        execution["argv"]
        == ["python3", "-I", "-B", "/observer/call.py", canonical(request).decode("ascii")],
        "Native return observation binds another invocation",
    )
    for stream in ("stdout", "stderr"):
        try:
            raw = base64.b64decode(execution[stream + "_base64"], validate=True)
        except ValueError as error:
            raise ContractError("Invalid native observation encoding") from error
        require(
            byte_digest(raw) == execution[stream + "_sha256"]
            and raw.decode("utf-8", errors="replace") == execution[stream],
            "Native return observation bytes changed",
        )
    if config["image"].startswith("sha256:"):
        require(execution["image_id"] == config["image"], "Native behavior image changed")
    witness = execution["isolation_witness"]
    require(
        witness["image_id"] == execution["image_id"]
        and witness["user"] == "65534:65534"
        and witness["network"] == "none"
        and witness["read_only_root"] is True
        and witness["privileged"] is False
        and "ALL" in witness["cap_drop"]
        and not witness["cap_add"]
        and any(
            value in {"no-new-privileges", "no-new-privileges:true"}
            for value in witness["security_options"]
        )
        and witness["bind_readonly"] == {"/observer": True}
        and witness["native_volumes"]
        == {"/workspace": "sessionsift-" + execution["owner"] + "-workspace"}
        and witness["memory"] == witness["memory_swap"] == 512 * 1024**2
        and witness["nano_cpus"] == 1_000_000_000
        and witness["pids_limit"] == 128
        and witness["tmpfs"] == {"/tmp": "rw,nosuid,nodev,size=128m"},
        "Native behavior isolation witness is invalid",
    )
    snapshot = execution["workspace_snapshot"]
    require(
        snapshot["schema"] == "sessionsift/native-workspace/v1"
        and snapshot["command_root"] == "/workspace/source"
        and snapshot["input_files"] == assets.inventory(submitted["files"]),
        "Native behavior did not observe the actual submission snapshot",
    )


def replay(body: Record, submitted: Record, details: Record) -> Record:
    config = validate_config(body)
    fields(details, ("behavior_profile", "checks"))
    require(
        details["behavior_profile"] == "python-behavior/v1"
        and set(details["checks"]) == set(config["checks"]),
        "Incomplete native behavior evidence",
    )
    decisions = {}
    containers = set()
    for key, check in config["checks"].items():
        recorded = details["checks"][key]
        if check["kind"] == "file":
            require(recorded == {"kind": "file"}, "Unexpected file-check observation")
            decisions[key] = file_decision(key, check, submitted)
            continue
        fields(recorded, ("kind", "probes"))
        require(
            recorded["kind"] == "python-call"
            and 1 <= len(recorded["probes"]) <= len(check["probes"]),
            "Incomplete native probe sequence",
        )
        passed = True
        for index, row in enumerate(recorded["probes"]):
            require(passed, "Native probe sequence continued after failure")
            fields(row, ("request", "execution"))
            request = fields(row["request"], ("input_id", "module", "function", "args", "kwargs"))
            probe = check["probes"][index]
            require(
                bool(re.fullmatch(r"[0-9a-f]{32}", request["input_id"]))
                and request["module"] == check["module"]
                and request["function"] == check["function"]
                and request["args"] == probe["args"]
                and request["kwargs"] == probe["kwargs"],
                "Native probe input changed",
            )
            execution = row["execution"]
            require(execution["container_id"] not in containers, "Reused native probe observation")
            containers.add(execution["container_id"])
            verify_observation(execution, request, config, submitted)
            passed = returned_value(execution, request, probe["expected"])
        require(
            not passed or len(recorded["probes"]) == len(check["probes"]),
            "Successful behavior verdict omitted mandatory probes",
        )
        decisions[key] = decision(
            passed, "Host compared actual native return data with the frozen target"
        )
    return decisions

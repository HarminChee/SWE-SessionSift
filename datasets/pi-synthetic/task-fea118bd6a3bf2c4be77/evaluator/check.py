"""Run one exact function-style task checker inside the declared isolated runtime."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import traceback


EVALUATOR = Path("/evaluator")
WORK = Path("/tmp/task-workspace")
spec = json.loads((EVALUATOR / "check-spec.json").read_bytes())
if list(sys.version_info[:3]) != spec["python_version"] or sys.platform != "linux" or os.getuid() != 65534:
    print("The declared isolated Python runtime is unavailable.", file=sys.stderr)
    raise SystemExit(2)
if spec["node_version"] is not None:
    if subprocess.check_output(["node", "--version"], text=True).strip() != spec["node_version"]:
        print("The declared Node runtime is unavailable.", file=sys.stderr)
        raise SystemExit(2)
WORK.mkdir()
for path in Path("/submission").rglob("*"):
    target = WORK / path.relative_to("/submission")
    if path.is_dir():
        target.mkdir(exist_ok=True)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
os.environ["CASE_WORK"] = str(WORK)
os.environ["CASE_SPEC"] = str(EVALUATOR / "check-spec.json")
os.chdir(WORK)
missing = [name for name in spec["required_outputs"] if not (WORK / name).is_file()]
checks = []
if missing:
    checks = [
        {"id": name, "passed": False, "reason": "Required requested output is absent: " + ", ".join(missing)}
        for name in spec["check_ids"]
    ]
else:
    module_spec = importlib.util.spec_from_file_location("published_native_function", EVALUATOR / "native_tests.py")
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[module_spec.name] = module
    module_spec.loader.exec_module(module)
    try:
        getattr(module, spec["checker"])()
    except Exception:
        failure = traceback.format_exc()[-3000:]
        seen = {row["id"] for row in module.RESULTS}
        module.RESULTS.extend(
            {"id": name, "passed": False, "error": failure}
            for name in spec["check_ids"] if name not in seen
        )
    rows = module.RESULTS
    if len(rows) != len(spec["check_ids"]) or {row["id"] for row in rows} != set(spec["check_ids"]):
        print("The complete native check plan did not execute.", file=sys.stderr)
        raise SystemExit(2)
    mapping = {row["id"]: row for row in rows}
    checks = [
        {
            "id": name,
            "passed": mapping[name]["passed"],
            "reason": "All native assertions passed." if mapping[name]["passed"]
            else mapping[name].get("error", "Native behavioral assertion failed."),
        }
        for name in spec["check_ids"]
    ]
print(json.dumps({"schema": "sessionsift.native-checks/v1", "checks": checks}, ensure_ascii=True))
raise SystemExit(0 if all(row["passed"] for row in checks) else 1)

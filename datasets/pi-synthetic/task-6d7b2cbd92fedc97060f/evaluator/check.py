"""Execute a pytest-independent native test class with Python's standard library."""

import contextlib
import importlib.util
import io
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
    print("The declared isolated Python runtime was not supplied.", file=sys.stderr)
    raise SystemExit(2)
if spec["node_version"] is not None:
    version = subprocess.check_output(["node", "--version"], text=True).strip()
    if version != spec["node_version"]:
        print("The declared Node runtime was not supplied.", file=sys.stderr)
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
os.chdir(WORK)
checks = []
missing = [name for name in spec["required_outputs"] if not (WORK / name).is_file()]
if missing:
    checks = [
        {"id": name, "passed": False, "reason": "Required requested output is absent: " + ", ".join(missing)}
        for name in spec["check_ids"]
    ]
else:
    native_spec = importlib.util.spec_from_file_location("published_native_checks", EVALUATOR / "native_tests.py")
    native = importlib.util.module_from_spec(native_spec)
    sys.modules[native_spec.name] = native
    native_spec.loader.exec_module(native)
    test_class = getattr(native, spec["test_class"])
    methods = sorted(name for name in vars(test_class) if name.startswith("test_"))
    if methods != sorted(spec["check_ids"]):
        print("The complete native test plan was not loaded.", file=sys.stderr)
        raise SystemExit(2)
    for name in spec["check_ids"]:
        stdout, stderr = io.StringIO(), io.StringIO()
        os.environ["PYTEST_CURRENT_TEST"] = spec["test_class"] + "::" + name
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                getattr(test_class(), name)()
            checks.append({"id": name, "passed": True, "reason": "All native assertions passed."})
        except Exception:
            checks.append({"id": name, "passed": False, "reason": traceback.format_exc()[-3000:]})
print(json.dumps({"schema": "sessionsift.native-checks/v1", "checks": checks}, ensure_ascii=True))
raise SystemExit(0 if all(row["passed"] for row in checks) else 1)

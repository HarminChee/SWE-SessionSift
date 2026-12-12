"""Portable, explicitly curated native task packages using the shared evaluator."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from . import assets
from .contracts import (
    ContractError,
    InfrastructureError,
    Record,
    aggregate,
    byte_digest,
    digest,
    fields,
    loads,
    require,
    text,
)
from .evaluators import NativeCommands, decision

SCHEMA = "sessionsift.dataset-package/v3"
ROLE_PREFIXES = {
    "instruction": "public/",
    "input": "input/",
    "reference": "reference/",
    "evaluator": "evaluator/",
}
CONTROL_FIELDS = {
    "reference": (),
    "empty": (),
    "whitespace": ("file",),
    "equivalent": ("file", "before", "after"),
    "replace": ("file", "before", "after", "target"),
}


class Package:
    def __init__(self, root: Path):
        self.root = root
        self.files = assets.capture(root)
        require("package.json" in self.files, "Missing package.json")
        self.manifest = fields(
            loads(assets.bytes_of(self.files["package.json"])),
            (
                "schema",
                "id",
                "title",
                "source",
                "framework",
                "runtime",
                "checks",
                "files",
                "controls",
            ),
        )
        value = self.manifest
        require(value["schema"] == SCHEMA, "Unsupported dataset package schema")
        require(
            value["framework"] == NativeCommands().binding(),
            "The package requires a different frozen framework implementation",
        )
        require(
            isinstance(value["id"], str) and bool(re.fullmatch(r"task-[0-9a-f]{20}", value["id"])),
            "Expected an anonymous package identity",
        )
        text(value["title"])
        source = fields(
            value["source"], ("dataset", "origin", "license", "url", "revision", "changes")
        )
        for item in source.values():
            text(item)
        require(
            source["origin"] in {"conversation_request", "upstream_simulated_user_not_human"},
            "Source origin must be explicit",
        )
        require(
            isinstance(value["files"], dict)
            and set(value["files"]) == set(self.files) - {"package.json"},
            "Package inventory must cover every file exactly",
        )
        roles = []
        for name, record in value["files"].items():
            assets.relative_path(name)
            fields(record, ("role", "bytes", "sha256"))
            role = record["role"]
            require(role in {*ROLE_PREFIXES, "metadata"}, "Unknown package file role")
            require(
                (role == "metadata" and name in {"README.md", "ATTRIBUTION.txt"})
                or (role in ROLE_PREFIXES and name.startswith(ROLE_PREFIXES[role])),
                "File is outside its declared role",
            )
            raw = assets.bytes_of(self.files[name])
            require(type(record["bytes"]) is int and record["bytes"] == len(raw), "Size mismatch")
            require(record["sha256"] == byte_digest(raw), "File hash mismatch")
            roles.append(role)
        require(roles.count("instruction") == 1, "Exactly one instruction is required")
        require("reference" in roles and "evaluator" in roles, "Missing reference or evaluator")
        require("ATTRIBUTION.txt" in value["files"], "Missing attribution and rights statement")
        require(
            isinstance(value["checks"], list) and value["checks"], "Missing task-specific checks"
        )
        check_ids = []
        for check in value["checks"]:
            fields(check, ("id", "quote", "description"))
            check_ids.append(text(check["id"]))
            require(text(check["quote"]) in self.instruction, "Check does not cite the request")
            text(check["description"])
        require(len(set(check_ids)) == len(check_ids), "Duplicate check identity")
        runtime = fields(value["runtime"], ("image", "platform", "command", "timeout"))
        require(
            isinstance(runtime["image"], str)
            and bool(re.fullmatch(r"[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}", runtime["image"])),
            "Portable runtime must name an immutable registry image",
        )
        require(runtime["platform"] == "linux/amd64", "Unsupported native platform")
        require(
            type(runtime["timeout"]) is int and 1 <= runtime["timeout"] <= 3600,
            "Invalid native timeout",
        )
        require(
            isinstance(runtime["command"], list)
            and runtime["command"]
            and all(isinstance(arg, str) and arg and "\0" not in arg for arg in runtime["command"]),
            "Invalid evaluator argv",
        )
        require(isinstance(value["controls"], list) and value["controls"], "Missing controls")
        names = set()
        kinds = set()
        for control in value["controls"]:
            fields(
                control,
                ("id", "kind", "expected"),
                ("file", "before", "after", "target"),
            )
            require(text(control["id"]) not in names, "Duplicate control identity")
            names.add(control["id"])
            kind = text(control["kind"])
            kinds.add(kind)
            require(
                kind in CONTROL_FIELDS,
                "Unknown control",
            )
            fields(control, ("id", "kind", "expected") + CONTROL_FIELDS[kind])
            expected = "SOLVED" if kind in {"reference", "whitespace", "equivalent"} else "UNSOLVED"
            require(control["expected"] == expected, "Control expectation conflicts with its role")
            if kind in {"whitespace", "replace", "equivalent"}:
                require(control.get("file") in self.role_files("reference"), "Unknown control file")
            if kind in {"replace", "equivalent"}:
                text(control.get("before"))
                text(control.get("after"), empty=True)
            if kind == "replace":
                require(control.get("target") in check_ids, "Control needs a task-specific target")
        require(
            {"reference", "whitespace", "empty", "replace"} <= kinds, "Control coverage incomplete"
        )
        self.identity = digest(value)

    @property
    def instruction(self) -> str:
        names = [
            name for name, row in self.manifest["files"].items() if row["role"] == "instruction"
        ]
        require(len(names) == 1, "Ambiguous instruction")
        return assets.bytes_of(self.files[names[0]]).decode("utf-8")

    def role_files(self, role: str) -> Record:
        prefix = ROLE_PREFIXES[role]
        return {
            name[len(prefix) :]: value
            for name, value in self.files.items()
            if name in self.manifest["files"] and self.manifest["files"][name]["role"] == role
        }

    def prepare(self, destination: Path) -> Record:
        require(
            not destination.resolve().is_relative_to(self.root.resolve()),
            "A workspace must be outside the immutable package",
        )
        public = self.role_files("input")
        assets.materialize(public, destination, writable=True)
        return {
            "package_id": self.manifest["id"],
            "package_binding": self.identity,
            "instruction": self.instruction,
            "input_files": assets.inventory(public),
            "references_or_evaluators_supplied": False,
        }

    def evaluate(self, files: Record, *, wsl_distro: str | None = None) -> Record:
        require(
            self.manifest["framework"] == NativeCommands().binding(),
            "Framework implementation changed after the package was loaded",
        )
        assets.validate(files)
        runtime = self.manifest["runtime"]
        value = {"answer": "", "files": files}
        context = {
            "criterion_ids": ["package"],
            "submission": value,
            "evaluation_id": digest(
                {"package": self.identity, "submission": value, "origin": "native_package_check"}
            ),
            "config": {
                "image": runtime["image"],
                "timeout": runtime["timeout"],
                "evaluator_files": self.role_files("evaluator"),
                "checks": {
                    "package": {
                        "argv": runtime["command"],
                        "pass_codes": [0],
                        "fail_codes": [1],
                    }
                },
            },
        }
        try:
            result = NativeCommands(wsl_distro=wsl_distro).evaluate(context)
        except InfrastructureError as error:
            return {
                "outcome": "INFRA_ERROR",
                "error": str(error),
                "package_binding": self.identity,
                "evidence": error.evidence,
            }
        observation = result["details"]["native_observations"]["package"]
        checks = fields(loads(observation["stdout"]), ("schema", "checks"))
        require(checks["schema"] == "sessionsift.native-checks/v1", "Unexpected checker response")
        require(isinstance(checks["checks"], list), "Checker decisions must be an array")
        decisions = {}
        for row in checks["checks"]:
            fields(row, ("id", "passed", "reason"))
            require(text(row["id"]) not in decisions, "Duplicate native decision")
            require(type(row["passed"]) is bool, "Native pass must be boolean")
            decisions[row["id"]] = decision(row["passed"], text(row["reason"]))
        outcome = aggregate(decisions, [row["id"] for row in self.manifest["checks"]])
        require(
            (outcome == "SOLVED") == (result["criteria"]["package"]["decision"] == "satisfied"),
            "Native exit and substantive check results disagree",
        )
        return {
            "package_id": self.manifest["id"],
            "package_binding": self.identity,
            "framework_binding": self.manifest["framework"],
            "submission_binding": digest(value),
            "outcome": outcome,
            "criteria": decisions,
            "native": observation,
            "formal_historical_R5_or_R6_claim": False,
        }

    def control_files(self, control: Record) -> Record:
        files = self.role_files("reference")
        if control["kind"] == "empty":
            return self.role_files("input")
        if control["kind"] in {"whitespace", "replace", "equivalent"}:
            name = control["file"]
            value = files[name]
            raw = assets.bytes_of(value).decode("utf-8")
            if control["kind"] == "whitespace":
                if raw.startswith("#!"):
                    first, newline, rest = raw.partition("\n")
                    require(bool(newline), "A shebang-only file has no implementation to vary")
                    raw = first + newline + "\n" + rest
                else:
                    raw = "\n" + raw
            else:
                require(
                    raw.count(control["before"]) == 1, "Control must replace one exact occurrence"
                )
                raw = raw.replace(control["before"], control["after"], 1)
            files[name] = assets.blob(raw, executable=value["executable"])
        return files

    def self_test(self, *, wsl_distro: str | None = None) -> Record:
        observations = []
        for control in self.manifest["controls"]:
            result = self.evaluate(self.control_files(control), wsl_distro=wsl_distro)
            passed = result["outcome"] == control["expected"]
            if control["kind"] == "replace" and passed:
                passed = result["criteria"][control["target"]]["decision"] == "violated"
            observations.append({"control": control["id"], "matched": passed, "result": result})
            if not passed:
                break
        return {
            "package_id": self.manifest["id"],
            "package_binding": self.identity,
            "framework_binding": self.manifest["framework"],
            "status": "passed" if all(row["matched"] for row in observations) else "failed",
            "observations": observations,
            "model_calls": 0,
            "independent_review_or_formal_qualification_claim": False,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "prepare", "check", "self-test"))
    parser.add_argument("package", type=Path)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--wsl-distro")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        package = Package(args.package)
        if args.action == "verify":
            result = {
                "package_id": package.manifest["id"],
                "package_binding": package.identity,
                "status": "byte_closure_verified_not_runtime_validation",
                "files": len(package.files),
            }
        elif args.action == "prepare":
            require(args.workspace is not None, "prepare requires a fresh --workspace")
            result = package.prepare(args.workspace)
        elif args.action == "check":
            require(args.workspace is not None, "check requires the actual --workspace")
            result = package.evaluate(assets.capture(args.workspace), wsl_distro=args.wsl_distro)
        else:
            result = package.self_test(wsl_distro=args.wsl_distro)
        if args.output is not None:
            require(
                not args.output.resolve().is_relative_to(args.package.resolve()),
                "Execution receipts must be outside the immutable package",
            )
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(result, stream, ensure_ascii=True, indent=2)
                stream.write("\n")
        print(json.dumps(result, ensure_ascii=True))
        return (
            3
            if result.get("status") == "failed"
            or result.get("outcome")
            in {
                "UNSOLVED",
                "NOT_EVALUABLE",
                "INFRA_ERROR",
            }
            else 0
        )
    except (ContractError, InfrastructureError, OSError, UnicodeDecodeError) as error:
        print(json.dumps({"status": "error", "error": str(error)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

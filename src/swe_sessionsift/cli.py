"""One public implementation behind JSON commands, agent tools and Python calls."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import sys
from importlib.resources import files
from pathlib import Path

from . import __version__, plugins
from .construction import recover
from .contracts import ContractError, InfrastructureError, Record, loads, obj, require
from .execution import collect, preflight_evaluation, score
from .privacy import scan
from .qualification import calibrate, project, qualify, review_packet
from .recovery import construction_contract, prepare
from .runtime import Docker
from .sources import SESSION_SCHEMA, adapt, anchors, normalize, snapshot_git
from .store import Store


def read_json(path: Path | None) -> Record:
    raw = path.read_bytes() if path else sys.stdin.buffer.read()
    require(len(raw) <= 256 * 1024 * 1024, "JSON input exceeds the declared transport limit")
    return obj(loads(raw.decode("utf-8-sig")))


def emit(value, output: Path | None = None) -> None:
    payload = (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + "\n").encode(
        "utf-8"
    )
    if output is None:
        sys.stdout.buffer.write(payload)
        sys.stdout.buffer.flush()
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            stream.write(payload)


def install_skill(destination: Path) -> Record:
    resource = files("swe_sessionsift").joinpath("resources", "skill")
    if not resource.is_dir():
        resource = Path(__file__).resolve().parents[2] / ".agents" / "skills" / "swe-sessionsift"
    require(resource.is_dir(), "Skill resource is absent from this installation")
    target = destination / "swe-sessionsift"
    require(
        not target.exists(), "Skill destination already exists; do not overwrite customizations"
    )
    for parent in (target, *target.parents):
        require(
            not parent.is_symlink() and not getattr(parent, "is_junction", lambda: False)(),
            "Skill destination traverses a link",
        )
    contents = [
        ("SKILL.md", resource.joinpath("SKILL.md").read_bytes()),
        ("references/contract.md", resource.joinpath("references", "contract.md").read_bytes()),
    ]
    for relative, payload in contents:
        output = target.joinpath(*relative.split("/"))
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            stream.write(payload)
    return {
        "status": "installed",
        "directory": str(target),
        "files": [item[0] for item in contents],
    }


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        description="Recover, qualify, run and evaluate source-bound tasks."
    )
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)
    for name, help_text in {
        "normalize": "Validate a session and preserve event order",
        "anchors": "List user requests in a normalized session",
        "recover": "Recover private drafts and holds from a session",
        "prepare": "Bind requirements and evidence to acceptance criteria",
        "calibrate": "Check an evaluator against its controls",
        "review-packet": "Assemble the evidence for independent review",
        "qualify": "Verify calibration and reviews, then freeze a case",
        "project": "Inspect the public inputs for one turn as a trusted host",
        "privacy-scan": "Check input for potentially sensitive values",
    }.items():
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--input", type=Path, help="UTF-8 JSON file; default: stdin")
        command.add_argument("--output", type=Path, help="New JSON file; never overwritten")
        if name == "recover":
            command.add_argument(
                "--constructor", help="Explicitly installed constructor entry point"
            )
        if name == "normalize":
            command.add_argument("--adapter", help="Explicitly installed adapter entry point")
        if name == "calibrate":
            command.add_argument("--evaluator", required=True)
            command.add_argument("--wsl-distro")
            command.add_argument(
                "--study", type=Path, help="Required durable ledger for model Judges"
            )
    for name, help_text in {
        "collect": "Capture a candidate attempt",
        "run": "Capture and score an attempt",
    }.items():
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--case", required=True, type=Path)
        command.add_argument("--study", required=True, type=Path)
        choice = command.add_mutually_exclusive_group(required=True)
        choice.add_argument("--harness", help="Installed trusted host harness")
        choice.add_argument(
            "--replay", type=Path, help="Explicit reply replay, never labelled a model run"
        )
        if name == "run":
            command.add_argument("--evaluator", required=True)
            command.add_argument("--wsl-distro")
    for name, help_text in {
        "score": "Grade a captured run using its calibrated evaluator",
        "audit": "Verify a stored capture and score",
        "status": "Inspect the study ledger",
    }.items():
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--study", required=True, type=Path)
        if name != "status":
            command.add_argument("--run-id", required=True)
        if name == "audit":
            command.add_argument(
                "--capture-only",
                action="store_true",
                help="Verify capture only, without certifying a score",
            )
        if name == "score":
            command.add_argument("--evaluator", required=True)
            command.add_argument("--wsl-distro")
    commands.add_parser("contract", help="Show session, evidence and task proposal fields")
    command = commands.add_parser(
        "snapshot", help="Read exact local Git objects; no fetch or product code"
    )
    command.add_argument("--git-dir", required=True, type=Path)
    command.add_argument("--revision", required=True)
    command.add_argument("--output", type=Path)
    command = commands.add_parser("install-skill", help="Copy the Agent Skill into another project")
    command.add_argument("--to", type=Path, default=Path(".agents") / "skills")
    command = commands.add_parser("doctor", help="Check the installation and optional Docker image")
    command.add_argument("--image")
    command.add_argument("--wsl-distro")
    commands.add_parser("plugins", help="List installed host extensions")
    return root


def _collect(args) -> Record:
    case = read_json(args.case)
    evaluator = None
    if args.command == "run":
        evaluator = plugins.evaluator(args.evaluator, wsl_distro=args.wsl_distro)
        preflight_evaluation(case, evaluator)
    store = Store(args.study)
    if args.replay:
        records = obj(read_json(args.replay), ("responses",))["responses"]
        require(isinstance(records, list), "Replay requires a responses array")
        cursor = 0

        def respond(packet, files):
            nonlocal cursor
            require(cursor < len(records), "Replay has fewer replies than required turns")
            value = records[cursor]
            cursor += 1
            return value

        harness = plugins.Harness("explicit-replay", "1", "replay", respond)
    else:
        harness = plugins.harness(args.harness)
    captured = collect(case, store, harness.respond, harness=harness.identity())
    if args.command == "collect":
        return captured
    require(evaluator is not None, "run requires its preflighted evaluator")
    return score(store, captured["run_id"], evaluator)


def main(argv: list[str] | None = None) -> int:
    cli = parser()
    args = cli.parse_args(argv)
    try:
        if args.command == "contract":
            result = construction_contract()
        elif args.command == "install-skill":
            result = install_skill(args.to)
        elif args.command == "snapshot":
            result = snapshot_git(args.git_dir, args.revision)
        elif args.command == "plugins":
            result = plugins.installed()
        elif args.command == "doctor":
            try:
                mcp_version = importlib.metadata.version("mcp")
            except importlib.metadata.PackageNotFoundError:
                mcp_version = None
            result = {
                "version": __version__,
                "python": sys.version.split()[0],
                "mcp": mcp_version,
                "models_configured_by_core": False,
                "research_data_required": False,
            }
            if args.image:
                result["docker"] = Docker(args.image, wsl_distro=args.wsl_distro).available()
        elif args.command in {"collect", "run"}:
            result = _collect(args)
        elif args.command == "status":
            result = Store(args.study, create=False).status()
        elif args.command == "audit":
            study = Store(args.study, create=False)
            result = (
                study.audit_capture(args.run_id) if args.capture_only else study.audit(args.run_id)
            )
        elif args.command == "score":
            result = score(
                Store(args.study, create=False),
                args.run_id,
                plugins.evaluator(args.evaluator, wsl_distro=args.wsl_distro),
            )
        else:
            data = read_json(args.input)
            if args.command == "normalize":
                obj(data, ("source",))
                require(not (args.adapter and "layout" in data), "Choose an adapter or a layout")
                result = (
                    plugins.load("adapters", args.adapter)(data["source"])
                    if args.adapter
                    else adapt(data["source"], data["layout"])
                    if "layout" in data
                    else normalize(data["source"])
                )
                from .sources import session_body

                session_body(result)
            elif args.command == "anchors":
                session = (
                    data
                    if data.get("schema") == SESSION_SCHEMA
                    else obj(data, ("session",))["session"]
                )
                result = anchors(session)
            elif args.command == "recover":
                result = recover(
                    data,
                    constructor=plugins.load("constructors", args.constructor)
                    if args.constructor
                    else None,
                )
            elif args.command == "prepare":
                obj(data, ("session", "proposal", "evidence"))
                result = prepare(data["session"], data["proposal"], data["evidence"])
            elif args.command == "calibrate":
                obj(data, ("draft", "controls"))
                evaluator = plugins.evaluator(args.evaluator, wsl_distro=args.wsl_distro)
                if args.study:
                    evaluator.store = Store(args.study)
                result = calibrate(data["draft"], data["controls"], evaluator)
            elif args.command == "review-packet":
                obj(data, ("draft", "calibration"))
                result = review_packet(data["draft"], data["calibration"])
            elif args.command == "qualify":
                obj(data, ("draft", "calibration", "reviews"))
                result = qualify(data["draft"], data["calibration"], data["reviews"])
            elif args.command == "project":
                obj(data, ("case",))
                result = project(data["case"], data.get("turn", 1), data.get("replies", []))
            elif args.command == "privacy-scan":
                findings = scan(data)
                result = {
                    "status": "hold" if findings else "no_pattern_findings",
                    "findings": findings,
                    "privacy_clearance_claimed": False,
                }
            else:
                raise ContractError("Unknown command")
        emit(result, getattr(args, "output", None))
        if args.command == "calibrate" and result["body"]["status"] != "passed":
            return 3
        if args.command == "recover" and any(t["status"] == "hold" for t in result["tasks"]):
            return 3
        if args.command == "privacy-scan" and result["status"] == "hold":
            return 3
        if isinstance(result, dict) and result.get("outcome") in {"NOT_EVALUABLE", "INFRA_ERROR"}:
            return 4
        return 0
    except (ContractError, InfrastructureError, OSError, KeyError, TypeError, ValueError) as error:
        cli.exit(2, f"swe-sessionsift: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())

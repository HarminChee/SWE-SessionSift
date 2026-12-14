"""Separated curator and candidate stdio servers; never multiplex their capabilities."""

from __future__ import annotations

import argparse
import fnmatch
import time
from pathlib import Path

from . import assets
from .construction import recover
from .contracts import ContractError, InfrastructureError, Record, loads, require
from .execution import CandidateRun
from .qualification import review_packet
from .recovery import construction_contract, prepare
from .runtime import Docker
from .sources import adapt, anchors, normalize
from .store import Store


def sdk():
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
    except ModuleNotFoundError as error:
        if error.name == "mcp":
            raise SystemExit('Install "swe-sessionsift[mcp]" to use MCP') from error
        raise
    return MCPServer, ToolError


def curator_server():
    MCPServer, ToolError = sdk()
    server = MCPServer("SWE-SessionSift curator")

    @server.tool()
    def describe_contract() -> dict:
        """Inspect the fields and choices used to normalize a session and prepare a task."""
        return construction_contract()

    @server.tool()
    def normalize_session(source: dict, layout: dict | None = None) -> dict:
        """Normalize explicitly authorized input. Unknown origins stay unknown, never inferred human."""
        try:
            return adapt(source, layout) if layout is not None else normalize(source)
        except (ContractError, KeyError, TypeError) as error:
            raise ToolError(str(error)) from error

    @server.tool()
    def suggest_task_anchors(session: dict) -> list[dict]:
        """Return source user anchors, not automatic episode boundaries or admitted tasks."""
        try:
            return anchors(session)
        except (ContractError, KeyError, TypeError) as error:
            raise ToolError(str(error)) from error

    @server.tool()
    def recover_tasks(data: dict) -> dict:
        """Recover local drafts and holds from an authorized export. No model calls or approvals."""
        try:
            return recover(data)
        except (ContractError, KeyError, TypeError) as error:
            raise ToolError(str(error)) from error

    @server.tool()
    def prepare_task(session: dict, proposal: dict, evidence: list[dict]) -> dict:
        """Validate exact requests, evidence, criteria, exposure and delivery; return a private draft."""
        try:
            return prepare(session, proposal, evidence)
        except (ContractError, KeyError, TypeError) as error:
            raise ToolError(str(error)) from error

    @server.tool()
    def inspect_review_packet(draft: dict, calibration: dict) -> dict:
        """Inspect complete calibration answers and decisions. This tool cannot approve or qualify."""
        try:
            return review_packet(draft, calibration)
        except (ContractError, KeyError, TypeError) as error:
            raise ToolError(str(error)) from error

    return server


def candidate_server(
    case: Record,
    store: Store,
    *,
    runtime: Docker | None = None,
    max_commands: int = 32,
    max_seconds: int = 600,
):
    MCPServer, ToolError = sdk()
    require(type(max_commands) is int and 0 <= max_commands <= 1000, "Invalid command budget")
    require(
        type(max_seconds) is int and 1 <= max_seconds <= 86_400, "Invalid candidate time budget"
    )
    server = MCPServer("SWE-SessionSift candidate")
    run = CandidateRun(
        case, store, harness={"id": "mcp-candidate", "version": "1", "kind": "agent"}
    )
    commands = 0

    def live():
        if not run.active and runtime is not None:
            try:
                runtime.available()
            except (InfrastructureError, ContractError) as error:
                raise ToolError(
                    "Native preflight failed; no candidate allowance was consumed"
                ) from error
        if run.started_at is not None and time.monotonic() - run.started_at >= max_seconds:
            run.fail("interrupted", "Candidate wall-clock budget exhausted")
            raise ToolError("Candidate time budget exhausted; this attempt cannot restart")
        try:
            return run.task()
        except ContractError as error:
            raise ToolError(str(error)) from error

    def writable(path: str) -> str:
        path = assets.relative_path(path)
        require(
            not run.dialogue.locked
            and run.body["delivery"]["kind"] == "files"
            and any(
                fnmatch.fnmatchcase(path, rule) for rule in run.body["delivery"]["allowed_paths"]
            ),
            "Path is outside the public edit scope",
        )
        return path

    @server.tool()
    def get_task() -> dict:
        """Read only the currently released request and file inventory. No rubric or future input."""
        value = live()
        if runtime is not None:
            value["native_runtime"] = {
                "command_root": "/workspace/source",
                "network": "none",
                "image": runtime.image,
                "command_timeout_seconds": runtime.timeout,
                "max_commands": max_commands,
            }
        run.observe({"kind": "public_task", "response": value})
        return value

    @server.tool()
    def read_file(path: str, offset: int = 0, limit: int = 16000) -> dict:
        """Read a released file slice. UTF-8 offsets are characters; binary offsets are bytes."""
        live()
        try:
            path = assets.relative_path(path)
            require(path in run.files, "File is absent or has not been released")
            require(
                type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 65536,
                "Invalid read bounds",
            )
            value = run.files[path]
            if value["encoding"] == "utf-8":
                payload = value["content"]
                require(offset <= len(payload), "Read begins beyond the file")
                result = {
                    "path": path,
                    "encoding": "utf-8",
                    "unit": "characters",
                    "offset": offset,
                    "content": payload[offset : offset + limit],
                    "total": len(payload),
                    "more": offset + limit < len(payload),
                }
            else:
                import base64

                payload = assets.bytes_of(value)
                require(offset <= len(payload), "Read begins beyond the file")
                result = {
                    "path": path,
                    "encoding": "base64",
                    "unit": "bytes",
                    "offset": offset,
                    "content": base64.b64encode(payload[offset : offset + limit]).decode("ascii"),
                    "total": len(payload),
                    "more": offset + limit < len(payload),
                }
            run.observe({"kind": "public_file_read", "response": result})
            return result
        except ContractError as error:
            raise ToolError(str(error)) from error

    @server.tool()
    def write_file(
        path: str, content: str, encoding: str = "utf-8", executable: bool = False
    ) -> dict:
        """Edit an allowed public file. No host path or evaluator file is addressable."""
        live()
        try:
            path = writable(path)
            updated = {
                **run.files,
                path: {"encoding": encoding, "content": content, "executable": executable},
            }
            assets.validate(updated)
            run.files = updated
            return {"path": path, "status": "written"}
        except ContractError as error:
            raise ToolError(str(error)) from error

    @server.tool()
    def delete_file(path: str) -> dict:
        """Delete an existing file only inside the public edit scope."""
        live()
        try:
            path = writable(path)
            require(path in run.files, "Cannot delete an absent file")
            del run.files[path]
            return {"path": path, "status": "deleted"}
        except ContractError as error:
            raise ToolError(str(error)) from error

    if runtime is not None:

        @server.tool()
        def run_command(argv: list[str]) -> dict:
            """Execute argv in /workspace/source on native Linux storage; only public files are present."""
            nonlocal commands
            live()
            if commands >= max_commands:
                raise ToolError("Command allowance exhausted; no additional execution was started")
            commands += 1
            try:
                result, captured = runtime.run_snapshot(argv, run.files)
                require(not run.dialogue.locked or captured == run.files, "Edits require approval")
                run.files = captured
                run.observe({"kind": "native_command", "result": result})
                return {
                    "exit_code": result["exit_code"],
                    "stdout": result["stdout"][:32000],
                    "stderr": result["stderr"][:32000],
                    "truncated": len(result["stdout"]) > 32000 or len(result["stderr"]) > 32000,
                }
            except (InfrastructureError, OSError) as error:
                run.fail("infrastructure_error", str(error), getattr(error, "evidence", {}))
                raise ToolError(
                    "Native infrastructure failed; details retained in the private host receipt"
                ) from error
            except ContractError as error:
                run.fail("protocol_error", str(error))
                raise ToolError(str(error)) from error

    @server.tool()
    def submit(answer: str, final: bool = False) -> dict:
        """Send a reply. Set final=true to end a conditional task when can_finalize is set."""
        live()
        try:
            return run.submit(
                {"answer": answer, "files": run.files, **({"final": True} if final else {})}
            )
        except ContractError as error:
            run.fail("protocol_error", str(error))
            raise ToolError(str(error)) from error

    return server, run


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=("curator", "candidate"), default="curator")
    parser.add_argument("--case", type=Path)
    parser.add_argument("--study", type=Path)
    parser.add_argument("--image")
    parser.add_argument("--wsl-distro")
    parser.add_argument("--command-timeout", type=int, default=30)
    parser.add_argument("--max-commands", type=int, default=32)
    parser.add_argument("--max-seconds", type=int, default=600)
    args = parser.parse_args(argv)
    if args.role == "curator":
        if args.case or args.study or args.image or args.wsl_distro:
            parser.error("Curator mode has no case mounts, study ledger or execution backend")
        curator_server().run(transport="stdio")
        return
    if args.case is None or args.study is None:
        parser.error("Candidate mode requires --case and --study")
    case = loads(args.case.read_bytes())
    runtime = (
        Docker(args.image, timeout=args.command_timeout, wsl_distro=args.wsl_distro)
        if args.image
        else None
    )
    if args.wsl_distro and runtime is None:
        parser.error("--wsl-distro needs an explicitly selected --image")
    server, run = candidate_server(
        case,
        Store(args.study),
        runtime=runtime,
        max_commands=args.max_commands,
        max_seconds=args.max_seconds,
    )
    try:
        server.run(transport="stdio")
    finally:
        if not run.closed:
            run.fail(
                "interrupted", "Candidate MCP server closed before a complete final submission"
            )


if __name__ == "__main__":
    main()

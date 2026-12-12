"""An explicitly selected, offline Docker backend. Never executes task code on the host."""

from __future__ import annotations

import base64
import csv
import io
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from .contracts import ContractError, InfrastructureError, Record, byte_digest, loads, require

_IMAGE = re.compile(r"^(?:sha256:[0-9a-f]{64}|[a-zA-Z0-9._:/-]+@sha256:[0-9a-f]{64})$")
CAPTURE_LIMIT = 8 * 1024 * 1024
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Docker:
    image: str
    timeout: int = 30
    memory: str = "512m"
    wsl_distro: str | None = None

    def __post_init__(self) -> None:
        require(
            bool(_IMAGE.fullmatch(self.image)), "Docker image must use an immutable digest or ID"
        )
        require(type(self.timeout) is int and 1 <= self.timeout <= 3600, "Invalid runtime timeout")
        require(
            bool(re.fullmatch(r"[1-9][0-9]*[mg]", self.memory)),
            "Memory needs an explicit m/g limit",
        )
        require(self.wsl_distro is None or os.name == "nt", "WSL backend is Windows-only")

    def _prefix(self) -> list[str]:
        if self.wsl_distro:
            return ["wsl.exe", "--distribution", self.wsl_distro, "--exec", "docker"]
        return ["docker"]

    def _call(self, arguments: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                [*self._prefix(), *arguments], capture_output=True, timeout=timeout
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise InfrastructureError(
                f"Docker operation {arguments[0]!r} failed: {error}"
            ) from error

    def _checked(self, arguments: list[str], *, timeout: int = 30) -> bytes:
        result = self._call(arguments, timeout=timeout)
        if result.returncode:
            raise InfrastructureError(
                f"Docker {arguments[0]} returned {result.returncode}: "
                + result.stderr.decode("utf-8", errors="replace")[:2000]
            )
        return result.stdout

    def _native_path(self, path: Path) -> str:
        resolved = path.resolve(strict=True)
        require(not path.is_symlink(), "Cannot mount a linked root")
        if not self.wsl_distro:
            return str(resolved)
        try:
            result = subprocess.run(
                [
                    "wsl.exe",
                    "--distribution",
                    self.wsl_distro,
                    "--exec",
                    "wslpath",
                    "-a",
                    "-u",
                    str(resolved),
                ],
                capture_output=True,
                timeout=30,
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise InfrastructureError(
                f"Cannot translate an owned mount for WSL: {error}"
            ) from error
        return result.stdout.decode("utf-8").strip()

    def _mount(self, source: Path, target: str, readonly: bool) -> str:
        value = io.StringIO()
        writer = csv.writer(value, lineterminator="")
        row = ["type=bind", "source=" + self._native_path(source), "target=" + target]
        if readonly:
            row.append("readonly")
        writer.writerow(row)
        return value.getvalue()

    def available(self) -> Record:
        image = loads(self._checked(["image", "inspect", self.image]))
        require(isinstance(image, list) and len(image) == 1, "Ambiguous image identity")
        return {
            "image_id": image[0]["Id"],
            "network": "none",
            "read_only_root": True,
            "non_root_user": "65534:65534",
            "task_code_on_host": False,
        }

    def _attached(self, container: str, owner: str) -> subprocess.CompletedProcess:
        command = [*self._prefix(), "start", "--attach", container]
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as error:
            raise InfrastructureError(f"Cannot start the owned container: {error}") from error
        buffers = {"stdout": bytearray(), "stderr": bytearray()}
        observed = {"stdout": 0, "stderr": 0}
        overflow = threading.Event()
        reader_errors = []

        def read(stream, name):
            try:
                while block := stream.read(65536):
                    observed[name] += len(block)
                    remaining = CAPTURE_LIMIT - len(buffers[name])
                    buffers[name].extend(block[:remaining])
                    if len(block) > remaining:
                        overflow.set()
            except OSError as error:
                reader_errors.append(str(error))
            finally:
                stream.close()

        readers = [
            threading.Thread(target=read, args=(stream, name), daemon=True)
            for stream, name in ((process.stdout, "stdout"), (process.stderr, "stderr"))
        ]
        for reader in readers:
            reader.start()
        deadline = time.monotonic() + self.timeout
        reason = None
        stop_error = None
        try:
            while process.poll() is None:
                if overflow.is_set():
                    reason = "Container output exceeded the per-stream capture limit"
                    break
                if time.monotonic() >= deadline:
                    reason = "Container command exceeded its frozen timeout"
                    break
                overflow.wait(0.05)
            if reason is not None:
                try:
                    self._owned(container, owner)
                    self._checked(["kill", container])
                except (InfrastructureError, ContractError) as error:
                    stop_error = str(error)
                if process.poll() is None:
                    process.kill()
            process.wait(timeout=10)
            for reader in readers:
                reader.join(timeout=10)
            if overflow.is_set() or reader_errors or any(reader.is_alive() for reader in readers):
                reason = reason or "Container output was oversized or incompletely captured"
            stdout, stderr = bytes(buffers["stdout"]), bytes(buffers["stderr"])
            if reason is not None:
                raise InfrastructureError(
                    reason,
                    {
                        "container_id": container,
                        "owner": owner,
                        "capture_limit": CAPTURE_LIMIT,
                        "observed_bytes": observed,
                        "output_limit_exceeded": overflow.is_set(),
                        "stdout_base64": base64.b64encode(stdout).decode("ascii"),
                        "stderr_base64": base64.b64encode(stderr).decode("ascii"),
                        "reader_errors": reader_errors,
                        "container_stop_error": stop_error,
                        "capture_complete": False,
                    },
                )
            return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
        except subprocess.TimeoutExpired as error:
            raise InfrastructureError(
                "Docker client did not close after bounded termination",
                {"container_id": container, "owner": owner},
            ) from error
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)

    def _owned(self, container: str, owner: str) -> Record:
        rows = loads(self._checked(["inspect", container]))
        require(isinstance(rows, list) and len(rows) == 1, "Missing owned container")
        row = rows[0]
        require(
            row["Id"] == container and row["Config"]["Labels"].get("sessionsift.owner") == owner,
            "Container ownership changed",
        )
        return row

    def _inspect(
        self, container: str, owner: str, targets: dict[str, bool], image_id: str
    ) -> Record:
        row = self._owned(container, owner)
        host = row["HostConfig"]
        memory = int(self.memory[:-1]) * (1024 ** (2 if self.memory[-1] == "m" else 3))
        require(
            row["Config"]["User"] == "65534:65534"
            and host["NetworkMode"] == "none"
            and host["ReadonlyRootfs"] is True
            and host["Privileged"] is False
            and row["Image"] == image_id
            and host["PidsLimit"] == 128
            and host["Memory"] == memory
            and host["MemorySwap"] == memory
            and host["NanoCpus"] == 1_000_000_000
            and "ALL" in (host["CapDrop"] or [])
            and not host.get("CapAdd")
            and any(
                item in {"no-new-privileges", "no-new-privileges:true"}
                for item in (host["SecurityOpt"] or [])
            ),
            "Docker did not apply the required isolation profile",
        )
        require(
            all(mount["Type"] in {"bind", "tmpfs"} for mount in row["Mounts"]),
            "Image introduced an undeclared volume",
        )
        actual = {
            mount["Destination"]: not mount["RW"]
            for mount in row["Mounts"]
            if mount["Type"] == "bind"
        }
        require(actual == targets, "Unexpected bind mount or write permission")
        require(
            host["Tmpfs"] == {"/tmp": "rw,nosuid,nodev,size=128m"},
            "Unexpected temporary mount profile",
        )
        return {
            "image_id": row["Image"],
            "user": row["Config"]["User"],
            "network": host["NetworkMode"],
            "read_only_root": host["ReadonlyRootfs"],
            "privileged": host["Privileged"],
            "cap_drop": host["CapDrop"],
            "cap_add": host.get("CapAdd"),
            "security_options": host["SecurityOpt"],
            "memory": host["Memory"],
            "memory_swap": host["MemorySwap"],
            "nano_cpus": host["NanoCpus"],
            "pids_limit": host["PidsLimit"],
            "bind_readonly": actual,
            "tmpfs": host["Tmpfs"],
        }

    def run(self, argv: list[str], workspace: Path, *, evaluator: Path | None = None) -> Record:
        require(
            isinstance(argv, list)
            and bool(argv)
            and all(isinstance(arg, str) and "\0" not in arg for arg in argv)
            and bool(argv[0]),
            "Command must be a nonempty argv array",
        )
        profile = self.available()
        owner = uuid.uuid4().hex
        work_target = "/submission" if evaluator else "/workspace"
        targets = {work_target: evaluator is not None}
        arguments = [
            "create",
            "--pull=never",
            "--name",
            "sessionsift-" + owner,
            "--label",
            "sessionsift.owner=" + owner,
            "--network",
            "none",
            "--read-only",
            "--user",
            "65534:65534",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            "128",
            "--memory",
            self.memory,
            "--memory-swap",
            self.memory,
            "--cpus",
            "1",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=128m",
            "--env",
            "PYTHONDONTWRITEBYTECODE=1",
            "--env",
            "HOME=/tmp",
            "--workdir",
            work_target,
            "--mount",
            self._mount(workspace, work_target, evaluator is not None),
        ]
        if evaluator:
            arguments.extend(["--mount", self._mount(evaluator, "/evaluator", True)])
            targets["/evaluator"] = True
        arguments.extend(["--entrypoint", argv[0], self.image, *argv[1:]])
        container = self._checked(arguments).decode("ascii").strip()
        require(bool(re.fullmatch(r"[0-9a-f]{64}", container)), "Missing full container identity")
        owned = False
        completed = None
        try:
            self._owned(container, owner)
            owned = True
            witness = self._inspect(container, owner, targets, profile["image_id"])
            result = self._attached(container, owner)
            state = loads(self._checked(["inspect", container]))[0]["State"]
            if state["OOMKilled"] or state["Error"] or state["Running"]:
                raise InfrastructureError(
                    "Container infrastructure did not produce a closed execution"
                )
            if result.returncode != state["ExitCode"]:
                raise InfrastructureError("Docker client completion disagrees with the native exit")
            completed = {
                "argv": argv,
                "exit_code": state["ExitCode"],
                "image_id": profile["image_id"],
                "container_id": container,
                "owner": owner,
                "isolation_witness": witness,
                "stdout": result.stdout.decode("utf-8", errors="replace"),
                "stderr": result.stderr.decode("utf-8", errors="replace"),
                "stdout_base64": base64.b64encode(result.stdout).decode("ascii"),
                "stderr_base64": base64.b64encode(result.stderr).decode("ascii"),
                "stdout_sha256": byte_digest(result.stdout),
                "stderr_sha256": byte_digest(result.stderr),
                "isolation": profile,
            }
            return completed
        finally:
            primary = sys.exc_info()[1]
            if owned:
                try:
                    self._owned(container, owner)
                    self._checked(["rm", "--force", container])
                except (InfrastructureError, ContractError) as error:
                    if primary is None:
                        raise InfrastructureError(
                            "Owned container cleanup failed",
                            {
                                "container_id": container,
                                "owner": owner,
                                "completed_execution": completed,
                                "cleanup_error": str(error),
                            },
                        ) from error
                    if isinstance(primary, InfrastructureError):
                        primary.evidence["cleanup_error"] = str(error)
                        primary.evidence["container_id"] = container
                    else:
                        _LOG.error("Cleanup failed for owned container %s: %s", container, error)

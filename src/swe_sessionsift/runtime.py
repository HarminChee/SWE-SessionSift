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
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import assets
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

    def _call(
        self, arguments: list[str], *, timeout: int = 30, payload: bytes | None = None
    ) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                [*self._prefix(), *arguments], input=payload, capture_output=True, timeout=timeout
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise InfrastructureError(
                f"Docker operation {arguments[0]!r} failed: {error}"
            ) from error

    def _checked(
        self, arguments: list[str], *, timeout: int = 30, payload: bytes | None = None
    ) -> bytes:
        result = self._call(arguments, timeout=timeout, payload=payload)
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

    def _attached(
        self,
        container: str,
        owner: str,
        *,
        command: list[str] | None = None,
        output_limit: int | None = None,
        stop_container: bool = True,
    ) -> subprocess.CompletedProcess:
        output_limit = CAPTURE_LIMIT if output_limit is None else output_limit
        command = command or [*self._prefix(), "start", "--attach", container]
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
                    limit = output_limit if name == "stdout" else CAPTURE_LIMIT
                    remaining = limit - len(buffers[name])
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
                if stop_container:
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
                        "capture_limit": output_limit,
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
        self,
        container: str,
        owner: str,
        targets: dict[str, bool],
        image_id: str,
        volumes: dict[str, str] | None = None,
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
        allowed_types = {"bind", "tmpfs"} | ({"volume"} if volumes else set())
        require(
            all(mount["Type"] in allowed_types for mount in row["Mounts"]),
            "Image introduced an undeclared volume",
        )
        actual = {
            mount["Destination"]: not mount["RW"]
            for mount in row["Mounts"]
            if mount["Type"] == "bind"
        }
        require(actual == targets, "Unexpected bind mount or write permission")
        observed_volumes = {
            mount["Destination"]: mount["Name"]
            for mount in row["Mounts"]
            if mount["Type"] == "volume" and mount["RW"]
        }
        require(
            observed_volumes == (volumes or {})
            and sum(mount["Type"] == "volume" for mount in row["Mounts"]) == len(observed_volumes),
            "Unexpected native volume or write permission",
        )
        for name in observed_volumes.values():
            self._owned_volume(name, owner)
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
            **({"native_volumes": observed_volumes} if volumes else {}),
        }

    def _owned_volume(self, name: str, owner: str) -> Record:
        rows = loads(self._checked(["volume", "inspect", name]))
        require(isinstance(rows, list) and len(rows) == 1, "Missing native workspace volume")
        volume = rows[0]
        require(
            volume["Name"] == name
            and volume["Driver"] == "local"
            and volume["Labels"].get("sessionsift.owner") == owner,
            "Native workspace volume ownership changed",
        )
        return volume

    def _snapshot(self, container: str, owner: str) -> tuple[Record, str]:
        self._owned(container, owner)
        result = self._attached(
            container,
            owner,
            command=[*self._prefix(), "cp", "--archive", container + ":/workspace/source/.", "-"],
            output_limit=assets.MAX_ARCHIVE_BYTES,
            stop_container=False,
        )
        if result.returncode:
            raise InfrastructureError(
                "Native snapshot transport failed: "
                + result.stderr.decode("utf-8", errors="replace")[:2000]
            )
        return assets.unpack(result.stdout), byte_digest(result.stdout)

    def run_snapshot(
        self, argv: list[str], files: Record, *, observer_files: Record | None = None
    ) -> tuple[Record, Record]:
        require(
            isinstance(argv, list)
            and bool(argv)
            and all(isinstance(arg, str) and "\0" not in arg for arg in argv)
            and bool(argv[0]),
            "Command must be a nonempty argv array",
        )
        assets.validate(files)
        profile = self.available()
        owner = uuid.uuid4().hex
        volume = "sessionsift-" + owner + "-workspace"
        container = None
        volume_owned = False
        container_owned = False
        completed = None
        with tempfile.TemporaryDirectory(prefix="sessionsift-observer-") as temporary:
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
                "/workspace/source",
                "--mount",
                "type=volume,source=" + volume + ",target=/workspace,volume-nocopy",
            ]
            targets = {}
            if observer_files is not None:
                observer = Path(temporary) / "observer"
                assets.materialize(observer_files, observer)
                arguments.extend(["--mount", self._mount(observer, "/observer", True)])
                targets["/observer"] = True
            arguments.extend(["--entrypoint", argv[0], self.image, *argv[1:]])
            try:
                created = (
                    self._checked(
                        [
                            "volume",
                            "create",
                            "--driver",
                            "local",
                            "--label",
                            "sessionsift.owner=" + owner,
                            volume,
                        ]
                    )
                    .decode("ascii")
                    .strip()
                )
                require(created == volume, "Unexpected native workspace volume identity")
                self._owned_volume(volume, owner)
                volume_owned = True
                container = self._checked(arguments).decode("ascii").strip()
                require(
                    bool(re.fullmatch(r"[0-9a-f]{64}", container)),
                    "Missing full container identity",
                )
                self._owned(container, owner)
                container_owned = True
                self._checked(
                    ["cp", "--archive", "-", container + ":/workspace"],
                    payload=assets.pack(files, prefix="source"),
                )
                initial, initial_archive = self._snapshot(container, owner)
                require(
                    assets.inventory(initial) == assets.inventory(files),
                    "Native staging changed input bytes or executable modes",
                )
                witness = self._inspect(
                    container, owner, targets, profile["image_id"], {"/workspace": volume}
                )
                process = self._attached(container, owner)
                state = self._owned(container, owner)["State"]
                if state["OOMKilled"] or state["Error"] or state["Running"]:
                    raise InfrastructureError("Native workspace execution did not close")
                if process.returncode != state["ExitCode"]:
                    raise InfrastructureError(
                        "Docker client completion disagrees with the native exit"
                    )
                captured, archive_hash = self._snapshot(container, owner)
                completed = {
                    "argv": argv,
                    "exit_code": state["ExitCode"],
                    "image_id": profile["image_id"],
                    "container_id": container,
                    "owner": owner,
                    "stdout": process.stdout.decode("utf-8", errors="replace"),
                    "stderr": process.stderr.decode("utf-8", errors="replace"),
                    "stdout_base64": base64.b64encode(process.stdout).decode("ascii"),
                    "stderr_base64": base64.b64encode(process.stderr).decode("ascii"),
                    "stdout_sha256": byte_digest(process.stdout),
                    "stderr_sha256": byte_digest(process.stderr),
                    "isolation": profile,
                    "isolation_witness": witness,
                    "workspace_snapshot": {
                        "schema": "sessionsift/native-workspace/v1",
                        "command_root": "/workspace/source",
                        "input_archive_sha256": initial_archive,
                        "output_archive_sha256": archive_hash,
                        "input_files": assets.inventory(files),
                        "output_files": assets.inventory(captured),
                    },
                }
                return completed, captured
            finally:
                primary = sys.exc_info()[1]
                cleanup_errors = []
                if container_owned and container is not None:
                    try:
                        self._owned(container, owner)
                        self._checked(["rm", "--force", container])
                    except (InfrastructureError, ContractError) as error:
                        cleanup_errors.append(str(error))
                if volume_owned:
                    try:
                        self._owned_volume(volume, owner)
                        self._checked(["volume", "rm", volume])
                    except (InfrastructureError, ContractError) as error:
                        cleanup_errors.append(str(error))
                if cleanup_errors:
                    evidence = {
                        "container_id": container,
                        "volume": volume,
                        "cleanup_errors": cleanup_errors,
                        "completed_execution": completed,
                    }
                    if primary is None:
                        raise InfrastructureError("Native workspace cleanup failed", evidence)
                    if isinstance(primary, InfrastructureError):
                        primary.evidence["workspace_cleanup"] = evidence
                    else:
                        _LOG.error("Native workspace cleanup failed: %s", cleanup_errors)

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

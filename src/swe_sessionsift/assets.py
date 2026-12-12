"""Portable regular-file snapshots; no implicit filesystem or repository access."""

from __future__ import annotations

import base64
import binascii
import io
import os
import re
import stat
import tarfile
from pathlib import Path, PurePosixPath

from .contracts import ContractError, Record, byte_digest, fields, obj, require, text

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TREE_BYTES = 64 * 1024 * 1024
MAX_FILES = 10_000
MAX_ARCHIVE_BYTES = MAX_TREE_BYTES + MAX_FILES * 4096 + 1024 * 1024
_RESERVED = re.compile(
    r"^(?:CON|PRN|AUX|NUL|COM[1-9\u00b9\u00b2\u00b3]|LPT[1-9\u00b9\u00b2\u00b3])(?:\.|$)", re.I
)


def relative_path(value: str) -> str:
    value = text(value, "file path")
    parts = PurePosixPath(value).parts
    require(
        not value.startswith("/") and "\\" not in value and ":" not in value,
        "File paths must be portable relative POSIX paths",
    )
    require(bool(parts) and "/".join(parts) == value, "Noncanonical file path")
    for part in parts:
        require(part not in {".", ".."} and part.rstrip(". ") == part, "Unsafe file path")
        require(
            not _RESERVED.match(part) and not any(ord(c) < 32 or c in '<>"|?*' for c in part),
            "Reserved or control-character file path",
        )
    return value


def blob(content: str, *, executable: bool = False) -> Record:
    return {"encoding": "utf-8", "content": text(content, empty=True), "executable": executable}


def from_bytes(content: bytes, *, executable: bool = False) -> Record:
    try:
        value = content.decode("utf-8")
    except UnicodeDecodeError:
        return {
            "encoding": "base64",
            "content": base64.b64encode(content).decode("ascii"),
            "executable": executable,
        }
    return blob(value, executable=executable)


def bytes_of(value: Record) -> bytes:
    fields(value, ("encoding", "content", "executable"))
    content = text(value["content"], "file content", empty=True)
    require(type(value["executable"]) is bool, "Executable flag must be boolean")
    require(value["encoding"] in {"utf-8", "base64"}, "Unknown file encoding")
    if value["encoding"] == "utf-8":
        result = content.encode("utf-8")
    else:
        try:
            result = base64.b64decode(content, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ContractError("Invalid base64 file content") from error
        require(base64.b64encode(result).decode("ascii") == content, "Noncanonical base64")
    require(len(result) <= MAX_FILE_BYTES, "File exceeds the declared 8 MiB limit")
    return result


def validate(files: Record) -> Record:
    obj(files)
    require(len(files) <= MAX_FILES, "File count exceeds the declared limit")
    components: dict[str, str] = {}
    file_names = set()
    total = 0
    for name, value in files.items():
        relative_path(name)
        total += len(bytes_of(value))
        parts = name.split("/")
        for index in range(1, len(parts) + 1):
            prefix = "/".join(parts[:index])
            key = prefix.casefold()
            require(
                key not in components or components[key] == prefix,
                "Case-colliding paths or directory components",
            )
            components[key] = prefix
            require(index == len(parts) or key not in file_names, "File/directory path collision")
        file_names.add(name.casefold())
    ordered = sorted(file_names)
    for name, following in zip(ordered, ordered[1:]):
        require(not following.startswith(name + "/"), "File/directory path collision")
    require(total <= MAX_TREE_BYTES, "Snapshot exceeds the declared 64 MiB limit")
    return files


def inventory(files: Record) -> list[Record]:
    return [
        {
            "path": name,
            "bytes": len(bytes_of(value)),
            "sha256": byte_digest(bytes_of(value)),
            "executable": value["executable"],
        }
        for name, value in sorted(validate(files).items())
    ]


def _regular(path: Path) -> os.stat_result:
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not path.is_symlink(), "Non-regular file in workspace")
    require(not getattr(info, "st_file_attributes", 0) & 0x400, "Reparse points are forbidden")
    require(
        info.st_nlink == 1 and info.st_ino != 0, "Unowned hardlink or unavailable file identity"
    )
    return info


def materialize(files: Record, root: Path, *, writable: bool = False) -> None:
    validate(files)
    root.mkdir(parents=True, exist_ok=False)
    for name, value in files.items():
        target = root.joinpath(*name.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(bytes_of(value))
        if os.name != "nt":
            target.chmod(
                (0o777 if value["executable"] else 0o666)
                if writable
                else (0o755 if value["executable"] else 0o644)
            )
    if writable and os.name != "nt":
        # This is a fresh public copy inside a private temporary parent, not the user's repository.
        root.chmod(0o777)
        for directory in root.rglob("*"):
            if directory.is_dir():
                directory.chmod(0o777)


def capture(root: Path, *, original: Record | None = None) -> Record:
    require(
        os.name != "nt",
        "Windows cannot attest POSIX executable modes; capture a native Docker snapshot instead",
    )
    require(root.is_dir() and not root.is_symlink(), "Missing or linked workspace root")
    result = {}
    for directory, children, names in os.walk(root, followlinks=False):
        for name in children:
            entry = Path(directory) / name
            info = entry.lstat()
            require(
                not entry.is_symlink() and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked directory in workspace",
            )
        for name in names:
            entry = Path(directory) / name
            info = _regular(entry)
            require(info.st_size <= MAX_FILE_BYTES, "Captured file exceeds size limit")
            relative = entry.relative_to(root).as_posix()
            executable = bool(info.st_mode & 0o111)
            result[relative] = from_bytes(entry.read_bytes(), executable=executable)
    return validate(result)


def pack(files: Record, *, prefix: str = "") -> bytes:
    validate(files)
    if prefix:
        relative_path(prefix)
    output = io.BytesIO()
    directories = {""}
    for name in files:
        parts = name.split("/")
        directories.update("/".join(parts[:index]) for index in range(1, len(parts)))
    with tarfile.open(fileobj=output, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name in sorted(directories, key=lambda value: (value.count("/"), value)):
            target = "/".join(part for part in (prefix, name) if part)
            info = tarfile.TarInfo(target or ".")
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            info.uid = info.gid = 65534
            archive.addfile(info)
        for name, value in sorted(files.items()):
            raw = bytes_of(value)
            info = tarfile.TarInfo("/".join(part for part in (prefix, name) if part))
            info.size = len(raw)
            info.mode = 0o755 if value["executable"] else 0o644
            info.uid = info.gid = 65534
            archive.addfile(info, io.BytesIO(raw))
    result = output.getvalue()
    require(len(result) <= MAX_ARCHIVE_BYTES, "Native snapshot archive exceeds its transport limit")
    return result


def unpack(payload: bytes) -> Record:
    require(
        len(payload) <= MAX_ARCHIVE_BYTES, "Native snapshot archive exceeds its transport limit"
    )
    result = {}
    names = set()
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
            for member in archive:
                name = member.name
                if name in {".", "./"}:
                    require(member.isdir(), "Invalid native snapshot root")
                    continue
                if name.startswith("./"):
                    name = name[2:]
                if member.isdir():
                    name = name.removesuffix("/")
                name = relative_path(name)
                require(name not in names, "Duplicate native archive member")
                names.add(name)
                require(
                    len(names) <= MAX_FILES * 2, "Native archive member count exceeds its limit"
                )
                require(
                    member.isdir() or (member.isfile() and not member.issparse()),
                    "Native snapshots reject links, sparse files and special objects",
                )
                if member.isdir():
                    continue
                require(
                    0 <= member.size <= MAX_FILE_BYTES,
                    "Native file exceeds the declared size limit",
                )
                total += member.size
                require(
                    total <= MAX_TREE_BYTES and len(result) < MAX_FILES,
                    "Native snapshot exceeds file-count or byte limits",
                )
                stream = archive.extractfile(member)
                require(stream is not None, "Native archive has no file payload")
                with stream:
                    raw = stream.read(MAX_FILE_BYTES + 1)
                require(len(raw) == member.size, "Native archive file payload is incomplete")
                result[name] = from_bytes(raw, executable=bool(member.mode & 0o111))
    except tarfile.TarError as error:
        raise ContractError(f"Invalid native snapshot archive: {error}") from error
    return validate(result)

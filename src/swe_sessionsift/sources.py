"""Explicit normalization and native Git snapshot acquisition without product execution."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import assets
from .contracts import Record, array, fields, obj, require, seal, text, unseal

SESSION_SCHEMA = "sessionsift/session/v1"
ROLES = {"user", "assistant", "tool", "system", "developer"}
ORIGINS = {"human", "agent", "unknown"}


def normalize(source: Record) -> Record:
    fields(source, ("id", "kind", "provenance", "messages"))
    require(source["kind"] in {"synthetic", "user_provided"}, "Unknown source kind")
    messages = []
    seen = set()
    for event in array(source["messages"], "messages"):
        fields(event, ("id", "role", "text", "origin"))
        event_id = text(event["id"], "event ID")
        require(event_id not in seen, "Duplicate event ID")
        require(event["role"] in ROLES and event["origin"] in ORIGINS, "Unknown role or origin")
        seen.add(event_id)
        messages.append(
            {
                "id": event_id,
                "role": event["role"],
                "text": text(event["text"], "event text", empty=event["role"] == "tool"),
                "origin": event["origin"],
            }
        )
    return seal(
        SESSION_SCHEMA,
        {
            "id": text(source["id"]),
            "kind": source["kind"],
            "provenance": text(source["provenance"]),
            "messages": messages,
        },
    )


def session_body(session: Record) -> Record:
    body = unseal(session, SESSION_SCHEMA)
    require(normalize(body) == session, "Noncanonical session")
    return body


def anchors(session: Record) -> list[Record]:
    return [
        {
            "event_id": event["id"],
            "text": event["text"],
            "human_attested": event["origin"] == "human",
            "admitted": False,
        }
        for event in session_body(session)["messages"]
        if event["role"] == "user"
    ]


def _field(record: Record, path: list[str]):
    current = record
    for key in array(path, "layout path"):
        current = obj(current, (text(key),))[key]
    return current


def adapt(source: Record, layout: Record) -> Record:
    fields(
        layout,
        ("session_id", "events", "event_id", "role", "text", "roles", "kind", "provenance"),
        ("origin", "origins"),
    )
    roles = obj(layout["roles"])
    messages = []
    for event in array(_field(source, layout["events"])):
        role = text(_field(event, layout["role"]))
        require(role in roles, "Unmapped source role")
        origin = "unknown"
        if "origin" in layout:
            require("origins" in layout, "Origin mapping required")
            native_origin = text(_field(event, layout["origin"]))
            require(native_origin in layout["origins"], "Unmapped source origin")
            origin = layout["origins"][native_origin]
        messages.append(
            {
                "id": _field(event, layout["event_id"]),
                "role": roles[role],
                "text": _field(event, layout["text"]),
                "origin": origin,
            }
        )
    return normalize(
        {
            "id": _field(source, layout["session_id"]),
            "kind": layout["kind"],
            "provenance": layout["provenance"],
            "messages": messages,
        }
    )


def snapshot_git(git_dir: Path, revision: str) -> Record:
    require(
        len(revision) in {40, 64} and all(c in "0123456789abcdef" for c in revision),
        "Use a full lowercase commit object ID, not a branch or revision expression",
    )
    environment = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"}

    def git(*arguments: str) -> bytes:
        result = subprocess.run(
            ["git", "--no-pager", "--git-dir", str(git_dir.resolve()), *arguments],
            capture_output=True,
            env=environment,
            timeout=60,
        )
        require(
            result.returncode == 0,
            "Git snapshot failed: " + result.stderr.decode("utf-8", errors="replace").strip(),
        )
        return result.stdout

    require(git("cat-file", "-t", revision).strip() == b"commit", "Revision must be a commit")
    files = {}
    objects = {}
    for row in git("ls-tree", "-r", "-z", revision).split(b"\0"):
        if not row:
            continue
        metadata, raw_name = row.split(b"\t", 1)
        mode, kind, oid = metadata.decode("ascii").split()
        require(
            kind == "blob" and mode in {"100644", "100755"},
            "Symlinks and submodules need a specialized snapshot adapter; nothing was omitted",
        )
        name = assets.relative_path(raw_name.decode("utf-8"))
        raw = git("cat-file", "blob", oid)
        files[name] = assets.from_bytes(raw, executable=mode == "100755")
        objects[name] = {"object_id": oid, "mode": mode}
    assets.validate(files)
    return seal(
        "sessionsift/git-snapshot/v1", {"revision": revision, "files": files, "objects": objects}
    )

"""Conservative exposure checks, not a guarantee of anonymization or data rights."""

from __future__ import annotations

import re
from typing import Any

from .assets import bytes_of
from .contracts import ContractError, Record

_PATTERNS = {
    "home_path": re.compile(r"(?:[A-Za-z]:[\\/]+Users[\\/]+|/(?:Users|home)/)[^\s/\\\"']+"),
    "github_token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    "private_key": re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"),
    "bearer_token": re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{24,}", re.I),
    "credential_assignment": re.compile(
        r"""(?i)\b(?:api[_-]?key|access[_-]?token|password)\s*[:=]\s*["']?([A-Za-z0-9_/+=.-]{20,})"""
    ),
}


def scan(value: Any, location: str = "$") -> list[Record]:
    findings = []
    if isinstance(value, str):
        for kind, pattern in _PATTERNS.items():
            findings.extend(
                {"kind": kind, "location": location, "start": match.start(), "end": match.end()}
                for match in pattern.finditer(value)
            )
    elif isinstance(value, dict):
        for key, item in value.items():
            findings.extend(scan(item, f"{location}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            findings.extend(scan(item, f"{location}[{index}]"))
    return findings


def check_public(prompts: list[str], files: Record) -> None:
    findings = scan(prompts)
    for name, value in files.items():
        findings.extend(scan(name, "file_path"))
        raw = bytes_of(value)
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        findings.extend(scan(decoded, f"files.{name}"))
    if findings:
        raise ContractError(
            f"Public input privacy hold: {len(findings)} finding(s); "
            "use privacy-scan locally for locations, then prepare a new version"
        )

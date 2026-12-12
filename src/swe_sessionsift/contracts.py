"""Canonical records and explicit errors shared by every interface."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

Record = dict[str, Any]
OUTCOMES = {"SOLVED", "UNSOLVED", "NOT_EVALUABLE", "INFRA_ERROR"}
DECISIONS = {"satisfied", "violated", "not_decidable"}


class ContractError(ValueError):
    """An input, binding or extension result violates the public protocol."""


class InfrastructureError(RuntimeError):
    """The host could not perform an operation; not an incorrect task answer."""

    def __init__(self, message: str, evidence: Record | None = None):
        super().__init__(message)
        self.evidence = evidence or {}


class AlreadyClaimedError(ContractError):
    """A case or grading slot has already consumed its allowance."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def obj(value: Any, required: tuple[str, ...] = (), *, label: str = "object") -> Record:
    require(isinstance(value, dict), f"{label} must be an object")
    require(all(isinstance(k, str) for k in value), f"{label} keys must be strings")
    require(all(k in value for k in required), f"{label} requires {', '.join(required)}")
    return value


def fields(value: Any, required: tuple[str, ...], optional: tuple[str, ...] = ()) -> Record:
    result = obj(value, required)
    require(
        set(result) <= set(required + optional),
        "Unexpected fields: " + ", ".join(sorted(set(result) - set(required + optional))),
    )
    return result


def text(value: Any, label: str = "text", *, empty: bool = False) -> str:
    require(isinstance(value, str), f"{label} must be text")
    require(empty or bool(value.strip()), f"{label} must not be empty")
    return value


def array(value: Any, label: str = "array", *, empty: bool = False) -> list:
    require(isinstance(value, list), f"{label} must be an array")
    require(empty or bool(value), f"{label} must not be empty")
    return value


def integer(value: Any, label: str, minimum: int = 0) -> int:
    require(type(value) is int and value >= minimum, f"{label} must be an integer >= {minimum}")
    return value


def reject_constant(value: str) -> None:
    raise ContractError(f"Non-finite JSON number is forbidden: {value}")


def _unique_pairs(pairs: list[tuple[str, Any]]) -> Record:
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def loads(value: str | bytes) -> Any:
    try:
        return json.loads(value, parse_constant=reject_constant, object_pairs_hook=_unique_pairs)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as error:
        raise ContractError(f"Invalid JSON: {error}") from error


def canonical(value: Any) -> bytes:
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("ascii")
    except (TypeError, ValueError, RecursionError) as error:
        raise ContractError(f"Not canonical JSON: {error}") from error


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def byte_digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def clone(value: Any) -> Any:
    return loads(canonical(value))


def seal(schema: str, body: Record) -> Record:
    return {"schema": schema, "id": digest({"schema": schema, "body": body}), "body": clone(body)}


def unseal(record: Record, schema: str) -> Record:
    fields(record, ("schema", "id", "body"))
    require(record["schema"] == schema, f"Expected schema {schema}")
    body = obj(record["body"])
    require(record["id"] == digest({"schema": schema, "body": body}), "Record digest mismatch")
    return body


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def aggregate(criteria: Record, required: list[str]) -> str:
    require(set(criteria) == set(required), "Every mandatory criterion needs exactly one decision")
    decisions = [row["decision"] for row in criteria.values()]
    require(all(value in DECISIONS for value in decisions), "Unknown criterion decision")
    if "violated" in decisions:
        return "UNSOLVED"
    if "not_decidable" in decisions:
        return "NOT_EVALUABLE"
    return "SOLVED"

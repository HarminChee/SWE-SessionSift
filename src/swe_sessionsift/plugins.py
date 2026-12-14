"""Explicitly installed, trusted host extensions; never imports a module named by task data."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import entry_points

from .contracts import Record, require, text
from .evaluators import Evaluator, FileAssertions, JsonFields, NativeCommands
from .native_behavior import PythonBehavior


@dataclass(frozen=True)
class Harness:
    name: str
    version: str
    kind: str
    respond: Callable[[Record, Record], Record]

    def identity(self) -> Record:
        require(self.kind in {"agent", "replay", "synthetic"}, "Unknown harness provenance")
        require(callable(self.respond), "Harness must be callable")
        return {"id": text(self.name), "version": text(self.version), "kind": self.kind}


def load(group: str, name: str):
    matches = list(entry_points(group="swe_sessionsift." + group, name=name))
    require(len(matches) == 1, f"Install exactly one {group} entry point named {name!r}")
    handler = matches[0].load()
    require(callable(handler), "Plugin entry point must be callable")
    return handler


def evaluator(name: str, *, wsl_distro: str | None = None) -> Evaluator:
    builtins = {
        JsonFields.evaluator_id: JsonFields,
        FileAssertions.evaluator_id: FileAssertions,
    }
    if name in builtins:
        return builtins[name]()
    if name == NativeCommands.evaluator_id:
        return NativeCommands(wsl_distro=wsl_distro)
    if name == PythonBehavior.evaluator_id:
        return PythonBehavior(wsl_distro=wsl_distro)
    value = load("evaluators", name)()
    require(isinstance(value, Evaluator), "Evaluator factory must return an Evaluator")
    return value


def harness(name: str) -> Harness:
    value = load("harnesses", name)()
    require(isinstance(value, Harness), "Harness factory must return a Harness")
    value.identity()
    return value


def installed() -> Record:
    return {
        group: [
            {
                "name": row.name,
                "distribution": row.dist.name if row.dist else None,
                "version": row.dist.version if row.dist else None,
            }
            for row in entry_points(group="swe_sessionsift." + group)
        ]
        for group in ("adapters", "constructors", "harnesses", "evaluators")
    }

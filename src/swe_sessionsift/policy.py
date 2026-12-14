"""Deterministic, replayable disclosure of frozen user replies."""

from __future__ import annotations

from . import assets
from .contracts import Record, array, clone, fields, integer, obj, require, text


def _phrase(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip("?.!")


def validate_policy(interaction: Record, ids: list[str], releases: list[Record]) -> None:
    if "policy" not in interaction:
        return
    require(interaction["mode"] == "multi_turn", "A release policy requires multiple turns")
    policy = fields(interaction["policy"], ("max_turns", "transitions"), ("edit_after",))
    limit = integer(policy["max_turns"], "max_turns", 2)
    require(limit <= 128, "Policy turn limit exceeds 128")
    rules = obj(policy["transitions"])
    require(set(rules) == set(ids[1:]), "Every later user message needs exactly one transition")
    depth = {ids[0]: 1}
    for key, release in zip(ids[1:], releases[1:]):
        rule = fields(rules[key], ("after", "when", "effect", "required"))
        require(type(rule["required"]) is bool, "Declare whether the stage is required")
        require(
            rule["effect"] in {"inform", "approve", "decline", "correct"}, "Unknown policy effect"
        )
        if rule["effect"] == "decline":
            require(not release["files"], "A refusal cannot disclose files")
        after = array(rule["after"], empty=True)
        require(
            all(text(parent) in depth for parent in after), "Prerequisites must precede the reply"
        )
        require(
            all(parent == ids[0] or rules[parent]["effect"] != "decline" for parent in after),
            "A refusal cannot authorize a later release",
        )
        depth[key] = 1 + max((depth[parent] for parent in after), default=1)
        require(depth[key] <= limit, "Policy cannot deliver a reply before the final turn")
        for condition in array(rule["when"]):
            fields(condition, (), ("request", "signal", "exit_code"))
            require(bool(condition), "Empty policy trigger")
            if "request" in condition:
                require(bool(_phrase(text(condition["request"]))), "Empty request phrase")
            if "signal" in condition:
                text(condition["signal"])
            if "exit_code" in condition:
                integer(condition["exit_code"], "exit_code")
    for key in array(policy.get("edit_after", []), empty=True):
        require(
            text(key) in rules and rules[key]["effect"] == "approve" and rules[key]["required"],
            "Edits can depend only on mandatory approval steps",
        )


def _matches(condition: Record, answer: str, observations: list[Record]) -> bool:
    if "request" in condition and _phrase(condition["request"]) != _phrase(answer):
        return False
    if "signal" in condition and not any(
        row.get("kind") == "policy_signal" and row.get("name") == condition["signal"]
        for row in observations
    ):
        return False
    if "exit_code" in condition and not any(
        row.get("kind") == "native_command" and row["result"]["exit_code"] == condition["exit_code"]
        for row in observations
    ):
        return False
    return True


class Dialogue:
    """One transition function for candidate execution, projection and offline audit."""

    def __init__(self, body: Record):
        self.body = body
        self.policy = body["interaction"].get("policy")
        self.pending = list(body["requests"])
        self.files_by_id = {row["request_id"]: row["files"] for row in body["releases"]}
        self.released: list[str] = []
        self.messages: list[Record] = []
        self.turn = 1
        self.closed = False
        self._release(
            self.pending[:] if body["interaction"]["mode"] == "single_turn" else self.pending[:1]
        )

    def _release(self, events: list[Record]) -> Record:
        additions = {}
        for row in events:
            self.pending.remove(row)
            self.released.append(row["id"])
            self.messages.append({"role": "user", "text": row["text"]})
            additions.update(self.files_by_id[row["id"]])
        return additions

    @property
    def locked(self) -> bool:
        return bool(
            self.policy and not set(self.policy.get("edit_after", [])) <= set(self.released)
        )

    def visible_files(self) -> Record:
        return {name: file for key in self.released for name, file in self.files_by_id[key].items()}

    def packet(self, case_id: str, files: Record) -> Record:
        require(not self.closed, "Interaction already ended")
        scope = clone(self.body["delivery"])
        if self.locked:
            scope["allowed_paths"] = []
        result = {
            "case_id": case_id,
            "turn": self.turn,
            "messages": clone(self.messages),
            "delivery": scope,
            "files": assets.inventory(files),
        }
        if self.policy:
            result["max_turns"] = self.policy["max_turns"]
            result["can_finalize"] = True
        else:
            result["total_turns"] = self.turn + len(self.pending)
        return result

    def advance(self, answer: str, observations: list[Record], final: bool = False) -> Record:
        require(not self.closed, "Cannot advance a closed dialogue")
        require(
            type(final) is bool and (self.policy or not final), "Explicit final requires a policy"
        )
        self.messages.append({"role": "assistant", "text": text(answer, empty=True)})
        if not self.pending or final or (self.policy and self.turn >= self.policy["max_turns"]):
            self.closed = True
            return {}
        events = self.pending[:1]
        if self.policy:
            rules = self.policy["transitions"]
            events = [
                row
                for row in self.pending
                if set(rules[row["id"]]["after"]) <= set(self.released)
                and any(
                    _matches(condition, answer, observations)
                    for condition in rules[row["id"]]["when"]
                )
            ]
            if any(rules[event["id"]]["effect"] == "decline" for event in events):
                events = [event for event in events if rules[event["id"]]["effect"] == "decline"]
            if not events:
                self.messages.append(
                    {
                        "role": "user",
                        "text": "No additional information is available for that request.",
                    }
                )
        self.turn += 1
        return self._release(events)

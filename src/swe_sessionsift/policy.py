"""Deterministic, replayable disclosure of frozen user replies."""

from __future__ import annotations

import re

from . import assets
from .contracts import Record, array, clone, fields, integer, obj, require, text


def _phrase(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip("?.!")


# Normalize only a single, affirmative information request. Preserve object order,
# qualifiers and identifiers. Never use token overlap to grant permissions.
_REQUEST = re.compile(
    r"^(?:please )?(?:(?:(?:can|could|would|will) you (?:please )?)?"
    r"(?:provide|share|send|give|show|supply|tell|forward|fetch)(?: (?:me|us))?"
    r"|(?:can|may|could) (?:i|we) (?:please )?(?:see|have|get|access|view)"
    r"|would you mind (?:sharing|sending|showing|providing)(?: (?:me|us))?"
    r"|what(?: is| are|'s)|which|i(?: need| would like)) "
)
_UNSAFE = re.compile(
    r"\b(?:not|never|no|without|unless|except|instead|before|after|if|either|or|and|"
    r"approve|approval|authorize|authorization|permission|allowed|grant|deny|refuse)\b|n't\b"
)
_OBJECT = re.compile(
    r"\b(?:file|document|logs?|snapshot|id|identifier|status|trace|code|details|report|evidence|record|output|message|request)\b"
)
_ALIASES = {"identifier": "id", "subsequent": "next", "following": "next", "msg": "message"}


def _intent(value: str) -> str | None:
    phrase = _phrase(value)
    if len(phrase) > 256 or _UNSAFE.search(phrase):
        return None
    phrase = re.sub(r",? please$", "", phrase)
    phrase, count = _REQUEST.subn("", phrase, count=1)
    if not count and not value.rstrip().endswith("?"):
        return None
    phrase = phrase.removeprefix("the ")
    if not re.fullmatch(r"[\w.-]+(?: [\w.-]+)*", phrase) or not _OBJECT.search(phrase):
        return None
    # Opaque references and paths can be case sensitive. Leave those to aliases.
    if re.search(r"[\d./_-]", phrase):
        return None
    normalized = " ".join(_ALIASES.get(word, word) for word in phrase.split())
    return re.sub(r"^id of (?:the )?(message|request|trace)$", r"\1 id", normalized)


def validate_policy(interaction: Record, ids: list[str], releases: list[Record]) -> None:
    if "policy" not in interaction:
        return
    require(interaction["mode"] == "multi_turn", "A release policy requires multiple turns")
    policy = fields(interaction["policy"], ("max_turns", "transitions"), ("edit_after", "matching"))
    require(
        policy.get("matching", "literal") in ("literal", "intent-v1"), "Unknown request matcher"
    )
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


def _observed(condition: Record, observations: list[Record]) -> bool:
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

    def _eligible(self, answer: str, observations: list[Record]) -> list[Record]:
        rules = self.policy["transitions"]
        literal = set()
        inferred = set()
        intent = _intent(answer) if self.policy.get("matching") == "intent-v1" else None
        for event in self.pending:
            key = event["id"]
            rule = rules[key]
            if not set(rule["after"]) <= set(self.released):
                continue
            for condition in rule["when"]:
                if not _observed(condition, observations):
                    continue
                phrase = condition.get("request")
                if phrase is None or _phrase(phrase) == _phrase(answer):
                    literal.add(key)
                elif intent and rule["effect"] == "inform" and _intent(phrase) == intent:
                    inferred.add(key)
        # Ambiguous paraphrases never release multiple stages. Explicit triggers
        # retain priority and can intentionally release several replies at once.
        matched = literal or (inferred if len(inferred) == 1 else set())
        declined = {key for key in matched if rules[key]["effect"] == "decline"}
        return [row for row in self.pending if row["id"] in (declined or matched)]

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
            events = self._eligible(answer, observations)
            if not events:
                self.messages.append(
                    {
                        "role": "user",
                        "text": "No additional information is available for that request.",
                    }
                )
        self.turn += 1
        return self._release(events)

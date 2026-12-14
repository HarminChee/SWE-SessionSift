"""Conservative, line-addressable evidence retrieval for private draft construction."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from .contracts import Record, require

Identity = tuple[str, str]
_LABELS = {"msg": "message", "email": "message", "req": "request", "pr": "pull request"}
_ID = re.compile(
    r"""\b(message|email|msg|trace|correlation|request|req|job|run|task|incident|ticket|issue|pull request|pr|event|order)"""
    r"""(?:[ _-]?id(?:entifier)?)?\b["']?\s*(?:(?:[:=#-]|is\b|was\b)\s*)?[`"']?"""
    r"""([a-z0-9]+(?:[_.-][a-z0-9]+)*)\b""",
    re.I,
)
_PATH = re.compile(
    r"(?<![\w./-])/?(?:[\w.-]+/)*[\w-]+\.(?:py|go|rs|tsx?|jsx?|java|kt|cpp|cs|rb|ya?ml|json|toml|md|txt|sql|sh|ini|xml)\b",
    re.I,
)
_JOIN = {"trace", "correlation"}
_STOP = set(
    "the a an to what how is why was were does do did can could please explain this that of in and for from it are show use using tell me with has have which will be been".split()
)
_WORDS = {
    "msg": "message",
    "email": "message",
    "identifier": "id",
    "undelivered": "delivery",
    "unprocessed": "process",
    "processed": "process",
    "processing": "process",
    "succeed": "success",
    "fail": "failure",
    "delivered": "delivery",
    "deliver": "delivery",
    "reached": "reach",
    "succeeded": "success",
    "successful": "success",
    "failed": "failure",
    "fails": "failure",
    "failing": "failure",
    "logs": "log",
    "codes": "code",
    "switch": "flag",
}
_PENDING = re.compile(
    r"\b(?:scheduled|planned|pending|expected|should|may|could|would|might|will|possibly|"
    r"unconfirmed|unknown|unverified|if|hypothetical|simulate|simulation|example|unclear|"
    r"whether|missing|assume|probably|apparently|perhaps)\b|\?"
)
_CAUSE = re.compile(r"\b(?:because|reason|cause|caused by|due to|error)\b", re.I)


@dataclass(frozen=True)
class _Outcome:
    """Separate a requested predicate from its polarity in a log record."""

    positive: re.Pattern[str]
    negative: re.Pattern[str]

    def read(self, value: str) -> bool | None:
        words = " ".join(re.findall(r"[a-z0-9'?]+", value.casefold().replace("’", "'")))
        if _PENDING.search(words):
            return None
        negative = self.negative.search(words) is not None
        remainder = self.negative.sub(" ", words)
        # An unparsed negation or a line asserting both states needs review.
        if re.search(r"\b(?:no|not|never|cannot|without|false)\b|n't\b", remainder):
            return None
        positive = self.positive.search(remainder) is not None
        return positive if positive != negative else None


_DELIVERY = _Outcome(
    re.compile(r"\b(?:delivered|delivery (?:completed|succeeded|success|successful))\b"),
    re.compile(
        r"\b(?:(?:not|never|wasn't|isn't) (?:yet )?delivered|undelivered|delivery failed|"
        r"failed delivery|failed to deliver|delivery failure|delivered (?:status )?(?:was |is )?"
        r"(?:false|no|0)|delivery (?:was |is )?unsuccessful)\b"
    ),
)
_PROCESSING = _Outcome(
    re.compile(r"\b(?:processed|processing (?:completed|succeeded|success|successful))\b"),
    re.compile(
        r"\b(?:(?:not|never|wasn't|isn't) (?:yet )?processed|unprocessed|failed to process|"
        r"processing (?:failed|failure)|processed (?:false|no|0))\b"
    ),
)
_EXECUTION = _Outcome(
    re.compile(r"\b(?:success|succeeded|successful|passed|completed successfully)\b"),
    re.compile(
        r"\b(?:fail|failed|failure|unsuccessful|did not succeed|didn't succeed|not successful)\b"
    ),
)


def _predicate(words: set[str], ids: frozenset[Identity]) -> _Outcome | None:
    if "delivery" in words and ("message" in words or ids):
        return _DELIVERY
    if "process" in words and ("message" in words or ids):
        return _PROCESSING
    if words & {"success", "failure", "status"} and any(
        k in {"job", "run", "task"} for k, _ in ids
    ):
        return _EXECUTION
    return None


def identities(value: str) -> frozenset[Identity]:
    """Keep identifier namespaces and opaque ID case. Avoid treating nouns as IDs."""
    found = {("path", m.group()) for m in _PATH.finditer(value)}
    for m in _ID.finditer(value):
        label, token = m[1].casefold(), m[2]
        prefix = value[m.start() : m.start(2)].casefold()
        if any(c.isdigit() for c in token) or re.search(r"(?:id|[:=#])[\"'\s:=#`]*$", prefix):
            if token.casefold() not in {
                "is",
                "was",
                "the",
                "of",
                "for",
                "and",
                "unknown",
                "missing",
            }:
                found.add((_LABELS.get(label, label), token))
    return frozenset(found)


def terms(value: str) -> set[str]:
    return {_WORDS.get(word, word) for word in re.findall(r"[^\W_]+", value.casefold())} - _STOP


@dataclass(frozen=True)
class _Line:
    source: str
    kind: str
    number: int
    quote: str
    ids: frozenset[Identity]

    def citation(self) -> Record:
        return {
            "source": self.source,
            "start": self.number,
            "end": self.number,
            "quote": self.quote,
        }


class EvidenceIndex:
    """Index explicit references once per session. Only one unambiguous join is allowed."""

    def __init__(self, evidence: list[Record]):
        self.lines: list[_Line] = []
        self.by_id: dict[Identity, list[_Line]] = defaultdict(list)
        for source in evidence:
            for number, value in enumerate(source["text"].splitlines(), 1):
                if not value.strip():
                    continue
                line = _Line(source["id"], source["kind"], number, value.strip(), identities(value))
                self.lines.append(line)
                for key in line.ids:
                    self.by_id[key].append(line)

    def paths(self, required: frozenset[Identity]) -> Iterator[tuple[_Line, ...]]:
        if not required:
            for line in self.lines:
                yield (line,)
            return
        kinds = {k for k, _ in required}
        if len(kinds) != len(required):
            return
        for line in self.by_id.get(min(required), []):
            if {item for item in line.ids if item[0] in kinds} != required:
                continue
            yield (line,)
            if kinds & (_JOIN | {"path"}) or line.kind != "observation":
                continue
            for key in sorted(line.ids):
                if key[0] not in _JOIN or sum(k == key[0] for k, _ in line.ids) != 1:
                    continue
                linked = self.by_id[key]
                owners = {item for row in linked for item in row.ids if item[0] in kinds}
                if owners != required:
                    continue
                for outcome in linked:
                    if outcome.kind != "observation" or any(k in kinds for k, _ in outcome.ids):
                        continue
                    if {item for item in outcome.ids if item[0] == key[0]} == {key}:
                        yield (line, outcome)

    def match(self, query: str) -> tuple[list[Record], str | None]:
        ids = identities(query)
        query_terms = terms(query)
        predicate = _predicate(query_terms, ids)
        if predicate and not any(k != "path" for k, _ in ids):
            return [], "Event outcome needs an explicit identifier"
        needs_cause = bool(ids and re.search(r"\b(?:why|cause|reason)\b", query, re.I))
        content = query_terms - {token for pair in ids for label in pair for token in terms(label)}
        if predicate and "process" in query_terms and "delivery" in query_terms:
            return [], "Separate processing and delivery into independent checks"
        hits = []
        states = set()
        for path in self.paths(ids):
            line = path[-1]
            if predicate:
                state = predicate.read(line.quote)
                if state is None or line.kind == "repository":
                    continue
                states.add(state)
            if needs_cause and not _CAUSE.search(line.quote):
                continue
            words = terms(line.quote)
            overlap = len(words & query_terms)
            if not predicate:
                # A matching ID alone says nothing about the requested property.
                if not overlap or (content and not words & content):
                    continue
                if not ids and overlap < min(2, len(query_terms)):
                    continue
            hits.append(((overlap, -len(path), -len(words - query_terms)), path))
        if len(states) > 1:
            return [], "Conflicting outcomes for the same event"
        if needs_cause and predicate and states:
            premise = predicate.read(query.rstrip("?"))
            if premise is not None and premise not in states:
                return [], "Observed outcome contradicts the premise of the causal question"
        if not hits:
            return [], "No evidence matching the requested subject and outcome"
        hits.sort(key=lambda hit: hit[0], reverse=True)
        if len(hits) > 1 and hits[0][0] == hits[1][0]:
            return [], "Ambiguous evidence"
        return [row.citation() for row in hits[0][1]], None


_SUBJECT = r"message|msg|email|request|job|incident|trace|ticket|event|order|issue"
_VALUE = r"[a-z0-9]+(?:[_.-][a-z0-9]+)*"
_REPLY = re.compile(
    rf"(?:(?:actually[,:]?\s+)?(?:i meant\s+)?|correction:\s+)"
    rf"(?:({_SUBJECT})(?:[ _-]?id)?\s*[:=#]?\s*)?({_VALUE})[.!]?",
    re.I,
)


def bind_reply(goal: str, reply: str, rule: Record | None) -> str | None:
    """Resolve one ID clarification without changing either original request."""
    if rule is not None and (not rule["required"] or rule["effect"] not in ("correct", "inform")):
        return None
    correction = rule is not None and rule["effect"] == "correct"
    match = _REPLY.fullmatch(reply.strip())
    if not match or not any(c.isdigit() for c in match[2]):
        return None
    mentions = list(re.finditer(rf"\b({_SUBJECT})(?:[ _-]?id)?\b", goal, re.I))
    if len(mentions) != 1:
        return None
    mention = mentions[0]
    label = mention[1].casefold()
    kind = _LABELS.get(label, label)
    given = (match[1] or label).casefold()
    if _LABELS.get(given, given) != kind:
        return None
    # A bare number can denote a count, duration or version. Bind it only if
    # every possible trigger asks for this specific identifier. An upfront
    # view has already been reviewed for disclosure by the curator.
    if not match[1] and rule is not None:
        for condition in rule["when"]:
            prompt = condition.get("request", "")
            asked = re.fullmatch(
                rf"(?:which|what(?: is)?|(?:could you )?(?:provide|give|send)) (?:the )?({_SUBJECT})(?:[ _-]?(?:id|identifier|number))?[?.!]*",
                prompt.strip(),
                re.I,
            )
            if not asked or _LABELS.get(asked[1].casefold(), asked[1].casefold()) != kind:
                return None
    original = identities(goal)
    if correction:
        previous = _ID.match(goal, mention.start())
        if not previous or original != {(kind, previous[2])}:
            return None
        start, end = previous.span(2)
    else:
        if original or match[0].casefold().startswith(("actually", "i meant", "correction:")):
            return None
        start, end = mention.span()
    replacement = match[2] if correction else f"{label} {match[2]}"
    resolved = goal[:start] + replacement + goal[end:]
    return resolved if identities(resolved) == {(kind, match[2])} else None


def validate_event_fact(requirement: str, claim: Record, index: EvidenceIndex) -> None:
    """Verify both a quoted excerpt and its full context, including possible negation."""
    required = frozenset(pair for pair in identities(requirement) if pair[0] != "path")
    if not required:
        return
    refs = claim["citations"]
    asserted = identities(claim["text"])
    actual = {pair for ref in refs for pair in identities(ref["quote"])}
    kinds = {kind for kind, _ in required}
    require(
        required <= actual
        and all(k not in kinds or (k, v) in required for k, v in actual | asserted),
        "Claim evidence does not identify the requested subject",
    )
    predicate = _predicate(terms(requirement), required)
    if not predicate:
        return
    stated = predicate.read(claim["text"])
    supported = False
    for path in index.paths(required):
        line = path[-1]
        outcome = predicate.read(line.quote)
        if outcome is None or line.kind == "repository":
            continue
        require(stated == outcome, "Unconfirmed or contradictory event evidence")
        if all(
            any(
                ref["source"] == point.source
                and ref["start"] <= point.number <= ref["end"]
                and (point.quote in ref["quote"] or ref["quote"] in point.quote)
                and (point != line or predicate.read(ref["quote"]) == outcome)
                for ref in refs
            )
            for point in path
        ):
            supported = True
    require(supported, "Event outcome needs a complete cited evidence path")

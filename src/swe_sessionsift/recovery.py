"""Recover only source-bound obligations; no historical answer becomes an oracle."""

from __future__ import annotations

from . import assets
from .contracts import (
    Record,
    array,
    byte_digest,
    clone,
    fields,
    integer,
    obj,
    require,
    seal,
    text,
    unseal,
)
from .evidence import EvidenceIndex, bind_reply, validate_event_fact
from .policy import Dialogue, validate_policy
from .privacy import check_public
from .sources import ORIGINS, ROLES, normalize, session_body

DRAFT_SCHEMA = "sessionsift/draft/v1"
REVIEW_CHECKS = (
    "human_goal_and_boundary",
    "requirements_complete",
    "chronology_and_interaction",
    "independent_ground_truth",
    "public_inputs_sufficient",
    "privacy_and_rights",
    "equivalent_solutions_allowed",
    "calibration_and_runtime_match",
)


# Field descriptions are shared by the CLI, the curator and the strict draft validator.
PROPOSAL_FIELDS = {
    "author": "Curator identity",
    "request_ids": ["Human user event ID, in source order"],
    "boundary": {
        "independent_delivery": "Boolean",
        "dependency_reduction": "Boolean",
        "independent_verdict": "Boolean",
        "rationale": "Why this goal can be evaluated on its own",
    },
    "interaction": {
        "mode": ["single_turn", "multi_turn"],
        "rationale": "Reason for the release schedule",
        "advance_safe": "Map later request IDs to reasons for early release, empty for multi_turn",
    },
    "requirements": [
        {"id": "ID", "request_id": "Event ID", "quote": "Exact excerpt", "text": "Requirement"}
    ],
    "claims": [
        {
            "id": "ID",
            "kind": ["fact", "target", "uncertain"],
            "text": "Acceptance claim",
            "citations": [
                {
                    "source": "Evidence ID",
                    "start": "First line (1-based)",
                    "end": "Last line (inclusive)",
                    "quote": "Exact excerpt",
                }
            ],
        }
    ],
    "criteria": [
        {
            "id": "ID",
            "requirement_ids": ["Requirement ID"],
            "claim_ids": ["Claim ID"],
            "pass_rule": "What establishes success",
            "fail_rule": "What establishes failure",
            "unknown_rule": "When the evidence cannot determine a verdict",
        }
    ],
    "releases": [
        {"request_id": "Event ID", "files": "Object mapping relative paths to file records"}
    ],
    "delivery": {
        "kind": ["answer", "files"],
        "allowed_paths": ["Edit pattern (empty list for answer)"],
    },
    "evaluator": {"id": "Evaluator ID", "config": "Evaluator configuration object"},
    "clearance": {
        "rights_basis": "Authorization for use",
        "public_inputs_reviewed": "Boolean",
        "private_evidence_reviewed": "Boolean",
    },
}


def construction_contract() -> Record:
    """Describe field names and choices without disclosing a session or case."""
    return {
        "schema": DRAFT_SCHEMA,
        "source": {
            "id": "Session ID",
            "kind": "user_provided",
            "provenance": "Origin and authorization",
            "messages": [
                {
                    "id": "Event ID",
                    "role": sorted(ROLES),
                    "origin": sorted(ORIGINS),
                    "text": "Original text",
                }
            ],
        },
        "recover": {
            "required": ["source or session", "author", "clearance"],
            "optional": ["inputs", "evidence", "policies", "native", "upfront"],
        },
        "conditional_policy": {
            "max_turns": "2 to 128",
            "matching": "intent-v1 or literal",
            "transitions": {
                "later request ID": {
                    "after": ["previously released request ID"],
                    "when": [
                        {"request": "exact phrase"},
                        {"signal": "host event"},
                        {"exit_code": 1},
                    ],
                    "effect": "inform, approve, decline or correct",
                    "required": "boolean",
                }
            },
            "edit_after": ["approval request ID"],
        },
        "prepare": ["session", "proposal", "evidence"],
        "proposal": clone(PROPOSAL_FIELDS),
        "evidence": [
            {
                "id": "ID",
                "kind": ["document", "repository", "observation"],
                "text": "Source text",
                "provenance": "Origin",
            }
        ],
        "next_stages": ["calibrate", "review-packet", "qualify"],
    }


def citation(ref: Record, sources: Record) -> None:
    fields(ref, ("source", "start", "end", "quote"))
    source = text(ref["source"], "citation source")
    require(source in sources, "Unknown evidence reference")
    lines = sources[source]["text"].splitlines()
    start, end = integer(ref["start"], "start line", 1), integer(ref["end"], "end line", 1)
    require(start <= end <= len(lines), "Evidence line bounds are invalid")
    require(
        text(ref["quote"], "citation quote") in "\n".join(lines[start - 1 : end]),
        "Citation quote is absent from its bound source slice",
    )


def check_clearance(value: Record) -> Record:
    clearance = fields(
        value,
        ("rights_basis", "public_inputs_reviewed", "private_evidence_reviewed"),
    )
    text(clearance["rights_basis"])
    require(
        clearance["public_inputs_reviewed"] is True
        and clearance["private_evidence_reviewed"] is True,
        "Explicit host data clearance required",
    )
    return clearance


def prepare(session: Record, proposal: Record, evidence: list[Record]) -> Record:
    # Freeze matcher semantics in newly authored drafts. Earlier drafts without
    # this field replay with literal matching for their entire lifetime.
    return _prepare(session, proposal, evidence, replay=False)


def _prepare(session: Record, proposal: Record, evidence: list[Record], *, replay: bool) -> Record:
    source = session_body(session)
    fields(proposal, tuple(PROPOSAL_FIELDS))
    ids = array(proposal["request_ids"], "request IDs")
    require(
        all(isinstance(key, str) for key in ids) and len(set(ids)) == len(ids),
        "Request IDs must be distinct strings",
    )
    selected = [event for event in source["messages"] if event["id"] in ids]
    require([event["id"] for event in selected] == ids, "Requests must preserve source order")
    require(
        all(event["role"] == "user" and event["origin"] == "human" for event in selected),
        "Only explicitly human-attested user requests may define tasks",
    )
    boundary = fields(
        proposal["boundary"],
        ("independent_delivery", "dependency_reduction", "independent_verdict", "rationale"),
    )
    require(
        all(
            boundary[key] is True
            for key in ("independent_delivery", "dependency_reduction", "independent_verdict")
        ),
        "Unsupported episode boundary; retain a hold rather than manufacturing a task",
    )
    text(boundary["rationale"])
    interaction = fields(
        proposal["interaction"], ("mode", "rationale", "advance_safe"), ("policy",)
    )
    require(interaction["mode"] in {"single_turn", "multi_turn"}, "Unknown interaction mode")
    text(interaction["rationale"])
    safe = obj(interaction["advance_safe"])
    if interaction["mode"] == "single_turn":
        require(
            set(safe) == set(ids[1:]), "Every later upfront request needs an advance-safe reason"
        )
        for value in safe.values():
            text(value)
    else:
        require(len(ids) >= 2 and not safe, "Multi-turn needs staged requests, not upfront answers")
    clearance = check_clearance(proposal["clearance"])
    releases = array(proposal["releases"], "input releases")
    require(
        [fields(row, ("request_id", "files"))["request_id"] for row in releases] == ids,
        "Input releases must match the complete request timeline",
    )
    validate_policy(interaction, ids, releases)

    sources = {}
    for item in array(evidence, "evidence", empty=True):
        fields(item, ("id", "kind", "text", "provenance"))
        key = text(item["id"], "evidence ID")
        require(
            key not in sources and not key.startswith("event:"), "Duplicate or reserved evidence ID"
        )
        require(
            item["kind"] in {"document", "repository", "observation"},
            "Historical assistant answers and patches are not independent evidence",
        )
        value = text(item["text"], "evidence text")
        sources[key] = {
            "kind": item["kind"],
            "text": value,
            "sha256": byte_digest(value.encode("utf-8")),
            "provenance": text(item["provenance"]),
        }
    for event in selected:
        sources["event:" + event["id"]] = {
            "kind": "request",
            "text": event["text"],
            "sha256": byte_digest(event["text"].encode("utf-8")),
            "provenance": "Selected original request; normative authority, not execution proof",
        }

    requirements = array(proposal["requirements"], "requirements")
    requirement_ids = set()
    by_id = {event["id"]: event for event in selected}
    for row in requirements:
        fields(row, ("id", "request_id", "quote", "text"))
        key = text(row["id"])
        require(
            key not in requirement_ids and row["request_id"] in by_id,
            "Duplicate requirement or unsourced request",
        )
        require(
            text(row["quote"]) in by_id[row["request_id"]]["text"],
            "Requirement quote is not in its original request",
        )
        text(row["text"])
        requirement_ids.add(key)
    require(
        {row["request_id"] for row in requirements} == set(ids),
        "Every selected request must have a covered requirement",
    )
    claims = array(proposal["claims"], "claims")
    claim_ids = set()
    for row in claims:
        fields(row, ("id", "kind", "text", "citations"))
        key = text(row["id"])
        require(
            key not in claim_ids and row["kind"] in {"fact", "target", "uncertain"},
            "Duplicate claim or unknown claim kind",
        )
        text(row["text"])
        for ref in array(row["citations"], "claim citations"):
            citation(ref, sources)
            require(
                row["kind"] != "fact" or sources[ref["source"]]["kind"] != "request",
                "A requested behavior is not evidence of an existing factual state",
            )
        claim_ids.add(key)
    criteria = array(proposal["criteria"], "criteria")
    requirements_by_id = {r["id"]: r for r in requirements}
    claims_by_id = {c["id"]: c for c in claims}
    index = None
    criterion_ids = set()
    covered = set()
    covered_claims = set()
    for row in criteria:
        fields(
            row, ("id", "requirement_ids", "claim_ids", "pass_rule", "fail_rule", "unknown_rule")
        )
        key = text(row["id"])
        reqs = array(row["requirement_ids"])
        refs = array(row["claim_ids"])
        require(
            key not in criterion_ids
            and len(set(reqs)) == len(reqs)
            and set(reqs) <= requirement_ids,
            "Invalid criterion requirement coverage",
        )
        require(
            len(set(refs)) == len(refs) and set(refs) <= claim_ids,
            "Criterion lacks independent claim coverage",
        )
        for field in ("pass_rule", "fail_rule", "unknown_rule"):
            text(row[field])
        linked = [requirements_by_id[r] for r in reqs]
        query = " ".join(r["quote"] for r in linked)
        if len(linked) == 2 and linked[0]["request_id"] != linked[1]["request_id"]:
            first, last = linked
            rule = interaction.get("policy", {}).get("transitions", {}).get(last["request_id"])
            query = bind_reply(first["quote"], last["quote"], rule) or query
        for ref_id in refs:
            claim = claims_by_id[ref_id]
            if claim["kind"] == "fact":
                if index is None:
                    index = EvidenceIndex(evidence)
                validate_event_fact(query, claim, index)
        criterion_ids.add(key)
        covered.update(reqs)
        covered_claims.update(refs)
    require(covered == requirement_ids, "Uncovered mandatory requirement")
    require(covered_claims == claim_ids, "Uncovered acceptance claim")
    delivery = fields(proposal["delivery"], ("kind", "allowed_paths"))
    require(delivery["kind"] in {"answer", "files"}, "Unknown delivery mode")
    allowed = array(delivery["allowed_paths"], empty=True)
    require(
        all(
            isinstance(pattern, str)
            and bool(pattern)
            and "\\" not in pattern
            and not pattern.startswith("/")
            and ".." not in pattern.split("/")
            and ":" not in pattern
            for pattern in allowed
        ),
        "Unsafe allowed-path pattern",
    )
    require(
        (delivery["kind"] == "answer" and not allowed)
        or (delivery["kind"] == "files" and bool(allowed)),
        "File delivery requires an explicit scope",
    )
    files = {}
    for row in releases:
        assets.validate(row["files"])
        require(
            not set(row["files"]) & set(files), "Later releases must not overwrite an earlier file"
        )
        files.update(row["files"])
    assets.validate(files)
    if not replay and "policy" in interaction:
        interaction = clone(interaction)
        interaction["policy"].setdefault("matching", "intent-v1")
    check_public([event["text"] for event in selected], files)
    evaluator = fields(proposal["evaluator"], ("id", "config"))
    text(evaluator["id"])
    obj(evaluator["config"])
    body = {
        "source_id": session["id"],
        "source_kind": source["kind"],
        "source_provenance": source["provenance"],
        "author": text(proposal["author"]),
        "requests": selected,
        "boundary": boundary,
        "interaction": interaction,
        "requirements": requirements,
        "claims": claims,
        "criteria": criteria,
        "sources": sources,
        "releases": releases,
        "delivery": delivery,
        "evaluator": evaluator,
        "clearance": clearance,
    }
    return seal(DRAFT_SCHEMA, body)


def checked_draft(draft: Record) -> Record:
    body = unseal(draft, DRAFT_SCHEMA)
    fields(
        body,
        (
            "source_id",
            "source_kind",
            "source_provenance",
            "author",
            "requests",
            "boundary",
            "interaction",
            "requirements",
            "claims",
            "criteria",
            "sources",
            "releases",
            "delivery",
            "evaluator",
            "clearance",
        ),
    )
    require(
        isinstance(body["source_id"], str)
        and len(body["source_id"]) == 64
        and all(c in "0123456789abcdef" for c in body["source_id"]),
        "Invalid source commitment",
    )
    for value in body["sources"].values():
        require(
            value["sha256"] == byte_digest(value["text"].encode("utf-8")), "Evidence bytes changed"
        )
    source = normalize(
        {
            "id": body["source_id"],
            "kind": body["source_kind"],
            "provenance": body["source_provenance"],
            "messages": body["requests"],
        }
    )
    proposal = {
        key: body[key]
        for key in (
            "author",
            "boundary",
            "interaction",
            "requirements",
            "claims",
            "criteria",
            "releases",
            "delivery",
            "evaluator",
            "clearance",
        )
    }
    proposal["request_ids"] = [row["id"] for row in body["requests"]]
    evidence = [
        {"id": key, **{name: row[name] for name in ("kind", "text", "provenance")}}
        for key, row in body["sources"].items()
        if not key.startswith("event:")
    ]
    replayed = _prepare(source, proposal, evidence, replay=True)["body"]
    replayed["source_id"] = body["source_id"]
    require(replayed == body, "Draft structure, sources or request projection is inconsistent")
    return body


def initial_files(body: Record, turn: int | None = None) -> Record:
    releases = body["releases"]
    if turn is not None and body["interaction"]["mode"] == "multi_turn":
        require(
            "policy" not in body["interaction"] or turn == 1,
            "Use the dialogue to reconstruct conditional files",
        )
        releases = releases[:turn]
    result = {}
    for release in releases:
        result.update(clone(release["files"]))
    return result


def public_turn(body: Record, case_id: str, turn: int, replies: list[str]) -> Record:
    integer(turn, "turn", 1)
    require(len(replies) == turn - 1, "Invalid turn history")
    dialogue = Dialogue(body)
    for reply in replies:
        dialogue.advance(reply, [])
    return dialogue.packet(case_id, dialogue.visible_files())

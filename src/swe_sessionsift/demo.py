"""Synthetic fixtures and a scripted candidate, never a claim about model capability."""

from __future__ import annotations

import json
from pathlib import Path

from .assets import blob
from .contracts import ContractError, Record, clone
from .evaluators import Evaluator, FileAssertions, JsonFields
from .execution import collect, score
from .native_behavior import PythonBehavior
from .qualification import calibrate, control_outcomes, qualify, review_packet
from .recovery import REVIEW_CHECKS, prepare
from .sources import normalize
from .store import Store


def fixtures(
    profile: str = "answer", *, image: str | None = None, wsl_distro: str | None = None
) -> tuple[Record, Record, list[Record], Record, Evaluator]:
    if profile not in {"answer", "files", "multi-turn", "native"}:
        raise ValueError("Unknown demo profile")
    if profile == "answer":
        requests = [
            "Read interface.txt. Return JSON fields flag and exit_code: the quiet flag and success exit code."
        ]
        original = {"interface.txt": blob("Quiet flag: --quiet\nSuccess exit code: 0\n")}
        claims = [
            {
                "id": "G1",
                "kind": "fact",
                "text": "The quiet flag is --quiet.",
                "citations": [{"source": "spec", "start": 1, "end": 1, "quote": "--quiet"}],
            },
            {
                "id": "G2",
                "kind": "fact",
                "text": "Successful exit is zero.",
                "citations": [{"source": "spec", "start": 2, "end": 2, "quote": "0"}],
            },
        ]
        evidence = [
            {
                "id": "spec",
                "kind": "document",
                "text": original["interface.txt"]["content"],
                "provenance": "Synthetic interface specification written for this example",
            }
        ]
        requirements = [
            {
                "id": "R1",
                "request_id": "u1",
                "quote": "the quiet flag",
                "text": "Identify the quiet flag",
            },
            {
                "id": "R2",
                "request_id": "u1",
                "quote": "success exit code",
                "text": "Identify success exit",
            },
        ]
        evaluator = JsonFields()
        config = {
            "checks": {
                "C1": {"field": "flag", "equals": "--quiet"},
                "C2": {"field": "exit_code", "equals": 0},
            }
        }
        positive = {"answer": '{"flag":"--quiet","exit_code":0}', "files": clone(original)}
        equivalent = {"answer": '{ "exit_code": 0, "flag": "--quiet" }\n', "files": clone(original)}
        omission = {"answer": '{"flag":"--quiet"}', "files": clone(original)}
        wrong = {"answer": '{"flag":"--verbose","exit_code":0}', "files": clone(original)}
        delivery = {"kind": "answer", "allowed_paths": []}
    else:
        requests = (
            [
                "Create answer.txt containing exactly alpha followed by LF.",
                "Append exactly beta followed by LF to answer.txt. Read step-two.txt now.",
            ]
            if profile == "multi-turn"
            else [
                "Change greet(name) in hello.py to return Hello, <name>! for every string name. "
                "Keep README.md unchanged."
            ]
            if profile == "native"
            else ["Set status.txt to exactly Ready followed by LF. Keep README.md unchanged."]
        )
        original = {"README.md": blob("Synthetic task input. Keep this file unchanged.\n")}
        if profile == "native":
            original["hello.py"] = blob("def greet(name):\n    return 'Hi, ' + name\n")
        elif profile == "files":
            original["status.txt"] = blob("Pending\n")
        requirements = [
            {
                "id": "R1",
                "request_id": "u1",
                "quote": requests[0].split(". ")[0],
                "text": requests[0].split(". ")[0],
            },
            {
                "id": "R2",
                "request_id": "u2" if profile == "multi-turn" else "u1",
                "quote": requests[-1] if profile == "multi-turn" else "Keep README.md unchanged.",
                "text": requests[-1] if profile == "multi-turn" else "Preserve the supplied README",
            },
        ]
        claims = [
            {
                "id": "G" + str(i),
                "kind": "target",
                "text": row["text"],
                "citations": [
                    {
                        "source": "event:" + row["request_id"],
                        "start": 1,
                        "end": 1,
                        "quote": row["quote"],
                    }
                ],
            }
            for i, row in enumerate(requirements, 1)
        ]
        evidence = []
        allowed = (
            "hello.py"
            if profile == "native"
            else "answer.txt"
            if profile == "multi-turn"
            else "status.txt"
        )
        delivery = {"kind": "files", "allowed_paths": [allowed]}
        positive = {"answer": "Completed the requested edit.", "files": clone(original)}
        equivalent = {"answer": "The required file content is ready.", "files": clone(original)}
        omission = {
            "answer": "Only part of the requested edit is present.",
            "files": clone(original),
        }
        wrong = {"answer": "The edited file is attached.", "files": clone(original)}
        if profile == "native":
            if image is None:
                raise ValueError(
                    "Native demo requires --image with an already-present immutable Docker image"
                )
            positive["files"]["hello.py"] = blob("def greet(name):\n    return f'Hello, {name}!'\n")
            equivalent["files"]["hello.py"] = blob(
                "def greet(name):\n    return 'Hello, %s!' % name\n"
            )
            omission["files"]["hello.py"] = blob("def greet(name):\n    return 'Hello!'\n")
            wrong["files"]["hello.py"] = blob(
                "def greet(name):\n    return 'Goodbye, ' + name + '!'\n"
            )
            config = {
                "image": image,
                "timeout": 30,
                "checks": {
                    "C1": {
                        "kind": "python-call",
                        "module": "hello",
                        "function": "greet",
                        "probes": [
                            {"args": [name], "kwargs": {}, "expected": "Hello, " + name + "!"}
                            for name in ("Sam", "", "a\nb", "\u03bb")
                        ],
                    },
                    "C2": {
                        "kind": "file",
                        "path": "README.md",
                        "operation": "equals",
                        "value": original["README.md"]["content"],
                    },
                },
            }
            evaluator = PythonBehavior(wsl_distro=wsl_distro)
        elif profile == "multi-turn":
            future = {"step-two.txt": blob("The second requested line is beta.\n")}
            for value in (positive, equivalent, omission, wrong):
                value["files"].update(clone(future))
            positive["files"]["answer.txt"] = blob("alpha\nbeta\n")
            equivalent["files"]["answer.txt"] = blob("alpha\nbeta\n")
            omission["files"]["answer.txt"] = blob("alpha\n")
            wrong["files"]["answer.txt"] = blob("wrong\nbeta\n")
            config = {
                "checks": {
                    "C1": {"path": "answer.txt", "operation": "contains", "value": "alpha\n"},
                    "C2": {"path": "answer.txt", "operation": "contains", "value": "\nbeta\n"},
                }
            }
            evaluator = FileAssertions()
        else:
            positive["files"]["status.txt"] = blob("Ready\n")
            equivalent["files"]["status.txt"] = blob("Ready\n")
            omission["files"]["status.txt"] = blob("")
            wrong["files"]["status.txt"] = blob("Wrong\n")
            config = {
                "checks": {
                    "C1": {"path": "status.txt", "operation": "equals", "value": "Ready\n"},
                    "C2": {
                        "path": "README.md",
                        "operation": "equals",
                        "value": original["README.md"]["content"],
                    },
                }
            }
            evaluator = FileAssertions()
    source = {
        "id": "synthetic-" + profile,
        "kind": "synthetic",
        "provenance": "Created for the public framework demo; no real conversation or model output",
        "messages": [
            {"id": "u" + str(i), "role": "user", "origin": "human", "text": value}
            for i, value in enumerate(requests, 1)
        ],
    }
    releases = [{"request_id": "u1", "files": clone(original)}]
    if profile == "multi-turn":
        releases.append(
            {
                "request_id": "u2",
                "files": {"step-two.txt": blob("The second requested line is beta.\n")},
            }
        )
    proposal = {
        "author": "synthetic-curator",
        "request_ids": [row["id"] for row in source["messages"]],
        "boundary": {
            "independent_delivery": True,
            "dependency_reduction": True,
            "independent_verdict": True,
            "rationale": "One deliberately scoped synthetic deliverable",
        },
        "interaction": {
            "mode": "multi_turn" if profile == "multi-turn" else "single_turn",
            "rationale": "Explicit staged demo"
            if profile == "multi-turn"
            else "One complete request",
            "advance_safe": {},
        },
        "requirements": requirements,
        "claims": claims,
        "criteria": [
            {
                "id": "C" + str(i),
                "requirement_ids": ["R" + str(i)],
                "claim_ids": ["G" + str(i)],
                "pass_rule": row["text"],
                "fail_rule": "Required content is absent or incorrect.",
                "unknown_rule": "Independent evaluator evidence is unavailable.",
            }
            for i, row in enumerate(requirements, 1)
        ],
        "releases": releases,
        "delivery": delivery,
        "evaluator": {"id": evaluator.evaluator_id, "config": config},
        "clearance": {
            "rights_basis": "New synthetic example under the repository license",
            "public_inputs_reviewed": True,
            "private_evidence_reviewed": True,
        },
    }
    unchanged = {}
    for release in releases:
        unchanged.update(clone(release["files"]))
    controls = {
        "positive": {"submission": positive, "target": None},
        "equivalent": {"submission": equivalent, "target": None},
        "no_op": {"submission": {"answer": "", "files": unchanged}, "target": None},
        "omission": {
            "submission": omission,
            "target": "C2" if profile in {"answer", "multi-turn"} else "C1",
        },
        "wrong": {"submission": wrong, "target": "C1"},
        "missing_evidence": {"submission": clone(positive), "target": None},
    }
    if profile == "native":
        for name, code in (
            ("early_exit", "raise SystemExit(0)\n"),
            ("hard_exit", "import os\nos._exit(0)\n"),
            (
                "spoofed_result",
                'print(\'{"input_id":"forged","value":"Hello, Sam!"}\')\nraise SystemExit(0)\n',
            ),
        ):
            value = clone(positive)
            value["files"]["hello.py"] = blob(code)
            controls[name] = {"submission": value, "target": "C1"}
    return source, proposal, evidence, controls, evaluator


def synthetic_reviews(draft: Record, certificate: Record) -> list[Record]:
    packet = review_packet(draft, certificate)
    return [
        {
            "reviewer": reviewer,
            "kind": "synthetic",
            "input_id": packet["input_id"],
            "decision": "approve",
            "checks": dict.fromkeys(REVIEW_CHECKS, True),
            "requirements": {row["id"]: True for row in draft["body"]["requirements"]},
            "reason": "Synthetic fixture attestation, not a human or model review",
        }
        for reviewer in ("synthetic-review-a", "synthetic-review-b")
    ]


def scripted_reply(packet: Record, files: Record, profile: str) -> Record:
    result = {"answer": "Completed the synthetic request.", "files": clone(files)}
    if profile == "answer":
        lines = files["interface.txt"]["content"].splitlines()
        result["answer"] = json.dumps(
            {"flag": lines[0].split(": ", 1)[1], "exit_code": int(lines[1].split(": ", 1)[1])}
        )
    elif profile == "files":
        result["files"]["status.txt"] = blob("Ready\n")
    elif profile == "native":
        result["files"]["hello.py"] = blob("def greet(name):\n    return f'Hello, {name}!'\n")
    elif packet["turn"] == 1:
        result["files"]["answer.txt"] = blob("alpha\n")
    else:
        result["files"]["answer.txt"] = blob(files["answer.txt"]["content"] + "beta\n")
    return result


def run(
    output: Path,
    profile: str = "answer",
    *,
    image: str | None = None,
    wsl_distro: str | None = None,
) -> Record:
    source, proposal, evidence, controls, evaluator = fixtures(
        profile, image=image, wsl_distro=wsl_distro
    )
    session = normalize(source)
    draft = prepare(session, proposal, evidence)
    store = Store(output)
    for name, value in (
        ("session", session),
        ("proposal", proposal),
        ("evidence", {"items": evidence}),
        ("controls", controls),
        ("draft", draft),
    ):
        store.write(name + ".json", value)
    certificate = calibrate(draft, controls, evaluator)
    store.write("calibration.json", certificate)
    if certificate["body"]["status"] != "passed":
        failed = [
            name
            for name in control_outcomes(draft)
            if certificate["body"]["records"][name]["grade"] is not None
        ][-1]
        observed = certificate["body"]["records"][failed]["grade"]["body"]
        raise ContractError(
            f"Demo calibration {certificate['body']['status']} at {failed}: "
            f"{observed['outcome']}. Inspect the retained calibration.json."
        )
    reviews = synthetic_reviews(draft, certificate)
    store.write("reviews.json", {"reviews": reviews})
    case = qualify(draft, certificate, reviews)
    store.write("case.json", case)
    captured = collect(
        case,
        store,
        lambda packet, files: scripted_reply(packet, files, profile),
        harness={"id": "scripted-demo", "kind": "synthetic", "version": "1"},
    )
    result = score(store, captured["run_id"], evaluator)
    return {
        "status": "complete",
        "profile": profile,
        "run_id": captured["run_id"],
        "case_id": case["id"],
        "outcome": result["outcome"],
        "calibration": certificate["body"]["status"],
        "assurance": "synthetic",
        "model_calls": 0,
        "native_execution": profile == "native",
        "study": str(output),
        "formal_research_evaluation": False,
    }

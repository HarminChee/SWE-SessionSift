"""Calibration is separate from review and admission; saved opinions are never resampled."""

from __future__ import annotations

from .contracts import Record, clone, digest, fields, obj, require, seal, text, unseal
from .evaluators import Evaluator, grade, submission, verify_grade
from .recovery import REVIEW_CHECKS, checked_draft, initial_files, public_turn

CALIBRATION_SCHEMA = "sessionsift/calibration/v1"
CASE_SCHEMA = "sessionsift/case/v1"
CONTROL_OUTCOMES = {
    "positive": "SOLVED",
    "equivalent": "SOLVED",
    "no_op": "UNSOLVED",
    "omission": "UNSOLVED",
    "wrong": "UNSOLVED",
    "missing_evidence": "NOT_EVALUABLE",
}


def control_outcomes(draft: Record) -> dict[str, str]:
    extra = {}
    if checked_draft(draft)["evaluator"]["id"] == "builtin/python-behavior-v1":
        extra = {"early_exit": "UNSOLVED", "hard_exit": "UNSOLVED", "spoofed_result": "UNSOLVED"}
    return {**CONTROL_OUTCOMES, **extra}


def _controls(draft: Record, controls: Record) -> None:
    body = checked_draft(draft)
    outcomes = control_outcomes(draft)
    negative = set(outcomes) - {"positive", "equivalent", "no_op", "missing_evidence"}
    require(
        set(obj(controls)) == set(outcomes), "The complete declared calibration matrix is required"
    )
    ids = {row["id"] for row in body["criteria"]}
    for name, row in controls.items():
        fields(row, ("submission", "target"))
        submission(row["submission"])
        require(
            (name in negative and row["target"] in ids)
            or (name not in negative and row["target"] is None),
            "Negative controls must declare their intended criterion defect",
        )
    require(
        controls["missing_evidence"]["submission"] == controls["positive"]["submission"],
        "Missing-evidence control must use the identical positive submission",
    )
    require(
        len(
            {
                digest(row["submission"])
                for name, row in controls.items()
                if name != "missing_evidence"
            }
        )
        == len(outcomes) - 1,
        "Control submissions must be distinct",
    )
    require(
        controls["no_op"]["submission"] == {"answer": "", "files": initial_files(body)},
        "The no-op control must be the actual unchanged input and an empty answer",
    )


def _passed(expected: str, control: Record, row: Record) -> bool:
    if row["outcome"] != expected:
        return False
    target = control["target"]
    return target is None or row["criteria"][target]["decision"] == "violated"


def calibrate(draft: Record, controls: Record, evaluator: Evaluator) -> Record:
    _controls(draft, controls)
    evaluator.preflight(draft)
    binding = evaluator.binding()
    outcomes = control_outcomes(draft)
    records = {name: {**clone(controls[name]), "grade": None} for name in outcomes}
    status = "passed"
    for name, expected in outcomes.items():
        control = controls[name]
        result = grade(
            draft,
            control["submission"],
            evaluator,
            f"calibration:{draft['id']}:{name}",
            evidence_available=name != "missing_evidence",
        )
        records[name] = {**clone(control), "grade": result}
        if not _passed(expected, control, result["body"]):
            status = (
                "blocked_infrastructure"
                if result["body"]["outcome"] == "INFRA_ERROR"
                else "rejected"
            )
            break
    return seal(
        CALIBRATION_SCHEMA,
        {"draft_id": draft["id"], "evaluator": binding, "status": status, "records": records},
    )


def verify_calibration(draft: Record, certificate: Record) -> Record:
    body = unseal(certificate, CALIBRATION_SCHEMA)
    fields(body, ("draft_id", "evaluator", "status", "records"))
    require(body["draft_id"] == draft["id"], "Calibration belongs to a different draft")
    controls = {
        name: {key: row[key] for key in ("submission", "target")}
        for name, row in body["records"].items()
    }
    _controls(draft, controls)
    status = "passed"
    for name, expected in control_outcomes(draft).items():
        control = body["records"][name]
        fields(control, ("submission", "target", "grade"))
        if status != "passed":
            require(control["grade"] is None, "Calibration continued after a stopping condition")
            continue
        require(control["grade"] is not None, "Calibration skipped a required control")
        row = verify_grade(
            control["grade"],
            draft,
            control["submission"],
            body["evaluator"],
            f"calibration:{draft['id']}:{name}",
            name != "missing_evidence",
        )
        if not _passed(expected, control, row):
            status = "blocked_infrastructure" if row["outcome"] == "INFRA_ERROR" else "rejected"
    require(body["status"] == status, "Calibration summary mismatch")
    return body


def review_packet(draft: Record, certificate: Record) -> Record:
    checked_draft(draft)
    verify_calibration(draft, certificate)
    return {
        "input_id": digest({"draft": draft["id"], "calibration": certificate["id"]}),
        "draft": clone(draft),
        "calibration": clone(certificate),
        "required_checks": list(REVIEW_CHECKS),
    }


def qualify(draft: Record, certificate: Record, reviews: list[Record]) -> Record:
    body = checked_draft(draft)
    calibration = verify_calibration(draft, certificate)
    require(calibration["status"] == "passed", "Failed calibration cannot be admitted")
    require(
        body["source_kind"] == "synthetic"
        or calibration["evaluator"].get("execution_kind") != "synthetic",
        "Synthetic Judges cannot qualify real source data",
    )
    packet = review_packet(draft, certificate)
    require(
        isinstance(reviews, list) and len(reviews) == 2, "Two separate review attestations required"
    )
    reviewers = set()
    for review in reviews:
        fields(
            review, ("reviewer", "kind", "input_id", "decision", "checks", "requirements", "reason")
        )
        reviewer = text(review["reviewer"])
        require(
            reviewer != body["author"] and reviewer not in reviewers,
            "Author and the two reviewers must have distinct host-declared identities",
        )
        reviewers.add(reviewer)
        require(review["kind"] in {"host_attestation", "synthetic"}, "Unknown review provenance")
        require(
            review["kind"] != "synthetic" or body["source_kind"] == "synthetic",
            "Synthetic review cannot qualify a real source",
        )
        require(
            review["input_id"] == packet["input_id"] and review["decision"] == "approve",
            "Unbound or non-affirmative review",
        )
        require(
            set(review["checks"]) == set(REVIEW_CHECKS)
            and all(value is True for value in review["checks"].values()),
            "Review checks are incomplete",
        )
        require(
            set(review["requirements"]) == {row["id"] for row in body["requirements"]}
            and all(value is True for value in review["requirements"].values()),
            "Review does not cover every requirement",
        )
        text(review["reason"])
    return seal(
        CASE_SCHEMA,
        {
            "draft": draft,
            "calibration": certificate,
            "reviews": reviews,
            "assurance": "synthetic" if body["source_kind"] == "synthetic" else "host_attested",
            "status": "qualified",
        },
    )


def checked_case(case: Record) -> Record:
    body = unseal(case, CASE_SCHEMA)
    fields(body, ("draft", "calibration", "reviews", "assurance", "status"))
    expected = qualify(body["draft"], body["calibration"], body["reviews"])
    require(expected == case, "Case no longer satisfies its qualification contract")
    return body


def project(case: Record, turn: int = 1, replies: list[str] | None = None) -> Record:
    qualified = checked_case(case)
    return public_turn(qualified["draft"]["body"], case["id"], turn, replies or [])

"""Source-bound operator review with explicit evidence; not an automatic semantic judge."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from swe_sessionsift import assets
from swe_sessionsift.contracts import (
    ContractError, aggregate, array, byte_digest, canonical, digest, fields,
    integer, loads, require, text,
)
from swe_sessionsift.evaluators import implementation_digest


def runtime_binding():
    return {
        "mode": "operator_semantic_review",
        "sdk_source_sha256": implementation_digest(),
        "consumer_sha256": byte_digest(Path(__file__).read_bytes()),
    }


class SemanticPackage:
    def __init__(self, root: Path):
        self.root = root
        self.files = assets.capture(root)
        require("package.json" in self.files, "Missing package.json")
        self.manifest = fields(loads(assets.bytes_of(self.files["package.json"])), (
            "schema", "id", "title", "source", "runtime", "files",
        ))
        require(self.manifest["schema"] == "sessionsift.semantic-review-package/v1", "Unsupported semantic package")
        text(self.manifest["id"])
        text(self.manifest["title"])
        source = fields(self.manifest["source"], ("dataset", "origin", "license", "url", "revision", "changes"))
        require(source["origin"] in {"conversation_request", "upstream_simulated_user_not_human", "synthetic_control"}, "Source origin must be explicit")
        for name in source:
            text(source[name])
        runtime = fields(self.manifest["runtime"], ("mode", "sdk_source_sha256", "consumer_sha256"))
        require(runtime == runtime_binding(), "The exact manual consumer and SDK implementation must match")
        declared = self.manifest["files"]
        require(isinstance(declared, dict) and set(declared) == set(self.files) - {"package.json"}, "Exact complete file inventory required")
        roles = []
        for name, record in declared.items():
            assets.relative_path(name)
            fields(record, ("role", "bytes", "sha256"))
            role = record["role"]
            require(
                (role == "instruction" and name == "public/task.txt")
                or (role == "input" and name.startswith("input/"))
                or (role == "reference" and name == "reference/answer.txt")
                or (role == "rubric" and name == "evaluator/rubric.json")
                or (role == "consumer" and name == "evaluator/review.py")
                or (role == "metadata" and name in {"README.md", "ATTRIBUTION.txt"}),
                "File is outside its declared role",
            )
            raw = assets.bytes_of(self.files[name])
            require(type(record["bytes"]) is int and len(raw) == record["bytes"], "Package size mismatch")
            require(byte_digest(raw) == record["sha256"], "Package byte binding mismatch")
            roles.append(role)
        require(all(roles.count(role) == 1 for role in ["instruction", "reference", "rubric", "consumer"]), "One complete task, reference, rubric and bound consumer are required")
        require(byte_digest(assets.bytes_of(self.files["evaluator/review.py"])) == runtime["consumer_sha256"], "Packaged consumer differs from the running implementation")
        self.rubric = fields(loads(assets.bytes_of(self.files["evaluator/rubric.json"])), ("schema", "criteria", "limits"))
        require(self.rubric["schema"] == "sessionsift.semantic-rubric/v1", "Unsupported rubric")
        self.criteria = array(self.rubric["criteria"], "criteria")
        for criterion in self.criteria:
            fields(criterion, ("id", "requirement", "pass_rule", "fail_rule"), ("evidence_policy",))
            for name in criterion:
                text(criterion[name], name)
            require(criterion.get("evidence_policy", "content") in {"content", "noncontradiction", "conditional_example"}, "Unknown host-bound criterion evidence policy")
        self.ids = [row["id"] for row in self.criteria]
        self.evidence_policies = {row["id"]: row.get("evidence_policy", "content") for row in self.criteria}
        require(len(self.ids) == len(set(self.ids)), "Duplicate criterion identity")
        text(self.rubric["limits"])
        self.identity = digest(self.manifest)

    def prepare(self, workspace: Path):
        public = {}
        for name, record in self.manifest["files"].items():
            if record["role"] == "instruction":
                public["task.txt"] = self.files[name]
            elif record["role"] == "input":
                public[name[len("input/"):]] = self.files[name]
        assets.materialize(public, workspace, writable=True)
        return {
            "status": "public_input_prepared",
            "package_id": self.manifest["id"],
            "package_binding": self.identity,
            "files": assets.inventory(public),
            "reference_or_rubric_materialized": False,
            "automatic_semantic_grading": False,
        }

    def review_packet(self, answer: str, *, evaluation_id: str, origin: str):
        text(answer, "actual answer", empty=True)
        text(evaluation_id, "stable evaluation ID")
        require(origin in {"submission", "synthetic_calibration"}, "Evaluation origin must be explicit")
        return {
            "schema": "sessionsift.operator-review-input/v1",
            "package_id": self.manifest["id"],
            "package_binding": self.identity,
            "answer_sha256": byte_digest(answer.encode()),
            "evaluation_id": evaluation_id,
            "evaluation_origin": origin,
            "actual_answer": answer,
            "task": assets.bytes_of(self.files["public/task.txt"]).decode(),
            "source_inputs": {
                name[len("input/"):]: value
                for name, value in self.files.items()
                if self.manifest["files"].get(name, {}).get("role") == "input"
            },
            "reference_answer": assets.bytes_of(self.files["reference/answer.txt"]).decode(),
            "rubric": self.rubric,
            "evidence_options": {
                identity: ["answer_span", "whole_answer_unresolved"] + {
                    "content": ["absence_in_complete_answer"],
                    "noncontradiction": ["whole_answer_noncontradiction"],
                    "conditional_example": ["condition_not_present"],
                }[self.evidence_policies[identity]]
                for identity in self.ids
            },
            "assessment_template": {
                "schema": "sessionsift.operator-assessment/v1",
                "origin": "explicit_operator_review",
                "package_binding": self.identity,
                "answer_sha256": byte_digest(answer.encode()),
                "evaluation_id": evaluation_id,
                "evaluation_origin": origin,
                "criteria": [
                    {
                        "id": identity, "decision": None, "reason": "",
                        "evidence": {"kind": "answer_span", "start": None, "end": None, "quote": ""},
                    }
                    for identity in self.ids
                ],
            },
            "instructions": (
                "An authorized operator must review the actual answer against the complete task, "
                "source inputs and rubric. The reference is not the Candidate's answer. "
                "Do not infer content from hashes or exact-wording similarity. "
                "Fill the assessment template only after reviewing; its null/empty placeholders are not valid decisions. "
                "Whole-answer noncontradiction or absent-condition evidence is allowed only for its host-bound rubric kind, never as a substitute for required positive content. "
                "This packet and the resulting assessment stay outside the Candidate workspace."
            ),
        }

    def evaluate(self, answer: str, assessment, *, evaluation_id: str, origin: str):
        text(answer, "actual answer", empty=True)
        text(evaluation_id, "stable evaluation ID")
        require(origin in {"submission", "synthetic_calibration"}, "Evaluation origin must be explicit")
        answer_hash = byte_digest(answer.encode())
        if assessment is None:
            return {
                "status": "OPERATOR_REVIEW_REQUIRED",
                "outcome": "NOT_EVALUABLE",
                "package_binding": self.identity,
                "answer_sha256": answer_hash,
                "evaluation_id": evaluation_id,
                "evaluation_origin": origin,
                "required_criteria": self.ids,
                "automatic_semantic_grading": False,
                "reason": "No operator assessment was supplied; no semantic approval is inferred.",
            }
        value = fields(assessment, ("schema", "origin", "package_binding", "answer_sha256", "evaluation_id", "evaluation_origin", "criteria"))
        require(value["schema"] == "sessionsift.operator-assessment/v1", "Unsupported assessment")
        require(value["origin"] == "explicit_operator_review", "A Candidate self-label is not an operator assessment")
        require(value["package_binding"] == self.identity, "Assessment belongs to another package")
        require(value["answer_sha256"] == answer_hash, "Assessment belongs to another actual answer")
        require(value["evaluation_id"] == evaluation_id and value["evaluation_origin"] == origin, "Assessment belongs to another evaluation or role")
        decisions = array(value["criteria"], "criterion decisions")
        require([row.get("id") for row in decisions] == self.ids, "Every fixed criterion must appear exactly once, in order")
        results = {}
        for row in decisions:
            fields(row, ("id", "decision", "reason", "evidence"))
            require(row["decision"] in {"satisfied", "violated", "not_decidable"}, "Invalid criterion decision")
            text(row["reason"], "substantive review reason")
            evidence = fields(row["evidence"], ("kind",), ("start", "end", "quote", "reviewed_answer_sha256"))
            policy = self.evidence_policies[row["id"]]
            if evidence["kind"] == "answer_span":
                fields(evidence, ("kind", "start", "end", "quote"))
                start = integer(evidence["start"], "answer span start")
                end = integer(evidence["end"], "answer span end")
                quote = text(evidence["quote"], "actual answer quote")
                require(start < end <= len(answer) and answer[start:end] == quote, "Evidence is not an exact span of the actual answer")
            elif evidence["kind"] == "absence_in_complete_answer":
                fields(evidence, ("kind", "reviewed_answer_sha256"))
                require(policy == "content", "Only required-content criteria use omission evidence")
                require(row["decision"] != "satisfied", "Absence cannot support a positive content claim")
                require(evidence["reviewed_answer_sha256"] == answer_hash, "Absence review belongs to another answer")
            elif evidence["kind"] in {"whole_answer_noncontradiction", "condition_not_present", "whole_answer_unresolved"}:
                fields(evidence, ("kind", "reviewed_answer_sha256"))
                require(evidence["reviewed_answer_sha256"] == answer_hash, "Whole-answer review belongs to another answer")
                if evidence["kind"] == "whole_answer_unresolved":
                    require(row["decision"] == "not_decidable", "Unresolved whole-answer evidence is not approval")
                else:
                    expected_policy = {
                        "whole_answer_noncontradiction": "noncontradiction",
                        "condition_not_present": "conditional_example",
                    }[evidence["kind"]]
                    require(policy == expected_policy and row["decision"] == "satisfied", "Evidence kind cannot change its host-bound criterion policy")
            else:
                raise ContractError("Unknown operator evidence kind")
            results[row["id"]] = {"decision": row["decision"], "reason": row["reason"], "evidence": evidence}
        return {
            "status": "operator_assessment_validated",
            "outcome": aggregate(results, self.ids),
            "package_binding": self.identity,
            "answer_sha256": answer_hash,
            "evaluation_id": evaluation_id,
            "evaluation_origin": origin,
            "criteria": results,
            "automatic_semantic_grading": False,
            "human_identity_or_independence_certified": False,
        }


def read_regular(path: Path) -> bytes:
    assets._regular(path)
    return path.read_bytes()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["verify", "prepare", "review-packet", "check"])
    parser.add_argument("package", type=Path)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--answer", type=Path)
    parser.add_argument("--assessment", type=Path)
    parser.add_argument("--evaluation-id")
    parser.add_argument("--origin", choices=["submission", "synthetic_calibration"])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        package = SemanticPackage(args.package)
        require(not args.output.resolve().is_relative_to(args.package.resolve()), "Write results outside the immutable package")
        if args.action == "verify":
            result = {"status": "byte_closure_verified_not_semantic_approval", "package_binding": package.identity}
        elif args.action == "prepare":
            require(args.workspace is not None, "A fresh Candidate workspace is required")
            require(not args.workspace.resolve().is_relative_to(args.package.resolve()), "Candidate workspace cannot be inside the immutable package")
            result = package.prepare(args.workspace)
        else:
            require(args.answer is not None, "The actual submitted answer is required")
            require(args.evaluation_id is not None and args.origin is not None, "A stable evaluation ID and explicit origin are required")
            answer = read_regular(args.answer).decode("utf-8")
            if args.action == "review-packet":
                require(not args.output.resolve().is_relative_to(args.answer.parent.resolve()), "Host review material cannot be written inside the Candidate answer directory")
                result = package.review_packet(answer, evaluation_id=args.evaluation_id, origin=args.origin)
            else:
                assessment = None
                if args.assessment is not None:
                    require(not args.assessment.resolve().is_relative_to(args.answer.parent.resolve()), "A Candidate-workspace assessment is not accepted as operator input")
                    assessment = loads(read_regular(args.assessment))
                result = package.evaluate(answer, assessment, evaluation_id=args.evaluation_id, origin=args.origin)
        with args.output.open("xb") as stream:
            stream.write(canonical(result) + b"\n")
    except (ContractError, OSError, UnicodeError) as error:
        print(str(error), file=sys.stderr)
        return 2
    status = "operator_review_packet_prepared" if args.action == "review-packet" else result["status"]
    print(status)
    return 3 if status == "OPERATOR_REVIEW_REQUIRED" else 0


if __name__ == "__main__":
    raise SystemExit(main())

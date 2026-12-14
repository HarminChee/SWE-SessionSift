"""Deterministic, native and evidence-grounded two-judge evaluation backends."""

from __future__ import annotations

import base64
import fnmatch
import inspect
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from . import __version__, assets
from .contracts import (
    DECISIONS,
    ContractError,
    InfrastructureError,
    Record,
    aggregate,
    array,
    byte_digest,
    canonical,
    clone,
    digest,
    fields,
    loads,
    obj,
    require,
    seal,
    text,
    unseal,
)
from .recovery import checked_draft, citation, initial_files
from .runtime import Docker

if TYPE_CHECKING:
    from .store import Store

GRADE_SCHEMA = "sessionsift/grade/v1"


def implementation_digest() -> str:
    root = Path(__file__).parent
    return digest({path.name: byte_digest(path.read_bytes()) for path in sorted(root.glob("*.py"))})


class Evaluator:
    evaluator_id = ""
    store: Store | None = None

    def binding(self) -> Record:
        source = inspect.getsourcefile(type(self))
        require(source is not None, "Evaluator requires a pin-able source implementation")
        return {
            "id": self.evaluator_id,
            "version": __version__,
            "framework_sha256": implementation_digest(),
            "implementation_sha256": byte_digest(Path(source).read_bytes()),
        }

    def evaluate(self, context: Record) -> Record:
        raise NotImplementedError

    def preflight(self, draft: Record) -> None:
        body = checked_draft(draft)
        require(body["evaluator"]["id"] == self.evaluator_id, "Wrong evaluator for this draft")


def decision(passed: bool, reason: str) -> Record:
    return {"decision": "satisfied" if passed else "violated", "reason": reason}


class JsonFields(Evaluator):
    evaluator_id = "builtin/json-fields-v1"

    def preflight(self, draft: Record) -> None:
        super().preflight(draft)
        body = checked_draft(draft)
        checks = fields(body["evaluator"]["config"], ("checks",))["checks"]
        require(
            set(obj(checks)) == {row["id"] for row in body["criteria"]},
            "JSON checks must cover every criterion",
        )
        for check in checks.values():
            fields(check, ("field", "equals"))
            text(check["field"], "JSON field name")

    def evaluate(self, context: Record) -> Record:
        checks = obj(context["config"], ("checks",))["checks"]
        require(
            set(checks) == set(context["criterion_ids"]), "JSON checks must cover every criterion"
        )
        try:
            answer = loads(context["submission"]["answer"])
        except ContractError:
            answer = None
        result = {}
        for key, check in checks.items():
            fields(check, ("field", "equals"))
            passed = (
                isinstance(answer, dict)
                and check["field"] in answer
                and (canonical(answer[check["field"]]) == canonical(check["equals"]))
            )
            result[key] = decision(
                passed, "Checked the submitted JSON field against its frozen value"
            )
        return {"criteria": result, "details": {}}


class FileAssertions(Evaluator):
    evaluator_id = "builtin/files-v1"

    def preflight(self, draft: Record) -> None:
        super().preflight(draft)
        body = checked_draft(draft)
        checks = fields(body["evaluator"]["config"], ("checks",))["checks"]
        require(
            set(obj(checks)) == {row["id"] for row in body["criteria"]},
            "File checks must cover every criterion",
        )
        for check in checks.values():
            fields(check, ("path", "operation", "value"))
            assets.relative_path(check["path"])
            operation = check["operation"]
            require(
                operation in {"equals", "contains", "absent", "sha256", "executable"},
                "Unknown file assertion",
            )
            if operation == "absent":
                require(check["value"] is None, "Absent assertion requires null")
            elif operation == "executable":
                require(type(check["value"]) is bool, "Executable assertion requires a boolean")
            else:
                text(check["value"], empty=operation != "sha256")

    def evaluate(self, context: Record) -> Record:
        checks = obj(context["config"], ("checks",))["checks"]
        require(
            set(checks) == set(context["criterion_ids"]), "File checks must cover every criterion"
        )
        result = {}
        for key, check in checks.items():
            fields(check, ("path", "operation", "value"))
            name = assets.relative_path(check["path"])
            operation = check["operation"]
            require(
                operation in {"equals", "contains", "absent", "sha256", "executable"},
                "Unknown file assertion",
            )
            files = context["submission"]["files"]
            passed = False
            if operation == "absent":
                require(
                    check["value"] is None, "Absent assertion does not accept an expected value"
                )
                passed = name not in files
            elif name in files:
                raw = assets.bytes_of(files[name])
                if operation == "executable":
                    require(type(check["value"]) is bool, "Executable assertion requires a boolean")
                    passed = files[name]["executable"] == check["value"]
                elif operation == "sha256":
                    passed = byte_digest(raw) == text(check["value"])
                else:
                    try:
                        value = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        value = None
                    expected = text(check["value"], empty=True)
                    passed = value is not None and (
                        value == expected if operation == "equals" else expected in value
                    )
            result[key] = decision(
                passed, f"Applied frozen {operation} assertion to submitted file"
            )
        return {"criteria": result, "details": {}}


class NativeCommands(Evaluator):
    evaluator_id = "builtin/native-v1"

    def __init__(self, *, wsl_distro: str | None = None):
        self.wsl_distro = wsl_distro

    def preflight(self, draft: Record) -> None:
        super().preflight(draft)
        body = checked_draft(draft)
        config = fields(
            body["evaluator"]["config"], ("image", "checks", "evaluator_files", "timeout")
        )
        assets.validate(config["evaluator_files"])
        require(
            set(obj(config["checks"])) == {row["id"] for row in body["criteria"]},
            "Native checks must cover every criterion",
        )
        for check in config["checks"].values():
            fields(check, ("argv", "pass_codes", "fail_codes"))
            argv = array(check["argv"])
            require(
                all(isinstance(arg, str) and "\0" not in arg for arg in argv) and bool(argv[0]),
                "Native check requires a valid argv",
            )
            passed, failed = set(check["pass_codes"]), set(check["fail_codes"])
            require(
                passed
                and failed
                and not passed & failed
                and all(type(code) is int and 0 <= code < 256 for code in passed | failed),
                "Declare disjoint pass/fail exit codes",
            )
        Docker(config["image"], timeout=config["timeout"], wsl_distro=self.wsl_distro).available()

    def evaluate(self, context: Record) -> Record:
        config = fields(context["config"], ("image", "checks", "evaluator_files", "timeout"))
        checks = obj(config["checks"])
        require(
            set(checks) == set(context["criterion_ids"]), "Native checks must cover every criterion"
        )
        runtime = Docker(config["image"], timeout=config["timeout"], wsl_distro=self.wsl_distro)
        results = {}
        observations = {}
        with tempfile.TemporaryDirectory(prefix="sessionsift-native-") as temporary:
            root = Path(temporary)
            assets.materialize(context["submission"]["files"], root / "submission")
            assets.materialize(config["evaluator_files"], root / "evaluator")
            for key, check in checks.items():
                fields(check, ("argv", "pass_codes", "fail_codes"))
                passed, failed = set(check["pass_codes"]), set(check["fail_codes"])
                require(
                    passed
                    and failed
                    and not passed & failed
                    and all(type(code) is int and 0 <= code < 256 for code in passed | failed),
                    "Declare disjoint pass/fail exit codes",
                )
                try:
                    result = runtime.run(
                        check["argv"], root / "submission", evaluator=root / "evaluator"
                    )
                except InfrastructureError as error:
                    raise InfrastructureError(
                        str(error),
                        {
                            "completed_observations": observations,
                            "failing_criterion": key,
                            "runtime_evidence": error.evidence,
                        },
                    ) from error
                result["submission_id"] = digest(context["submission"])
                result["evaluator_files_id"] = digest(config["evaluator_files"])
                result["evaluation_id"] = context["evaluation_id"]
                observations[key] = result
                if result["exit_code"] not in passed | failed:
                    raise InfrastructureError(
                        "Native checker returned an unclassified exit code",
                        {"native_observations": observations},
                    )
                results[key] = decision(
                    result["exit_code"] in passed, "Actual isolated checker exit"
                )
        return {"criteria": results, "details": {"native_observations": observations}}


def validate_judgment(value: Record, context: Record) -> Record:
    fields(value, ("input_id", "criteria"))
    require(
        value["input_id"] == context["input_id"], "Judge response binds another evaluation input"
    )
    criteria = obj(value["criteria"])
    require(set(criteria) == set(context["criterion_ids"]), "Incomplete or invented Judge criteria")
    answer_sources = {"answer": {"text": context["submission"]["answer"]}}
    for name, content in context["submission"]["files"].items():
        if content["encoding"] == "utf-8":
            answer_sources["file:" + name] = {"text": content["content"]}
    for row in criteria.values():
        fields(row, ("decision", "reason", "evidence", "submission"), ("omitted_claim",))
        require(row["decision"] in DECISIONS, "Invalid Judge decision")
        text(row["reason"])
        for ref in array(row["evidence"], empty=True):
            citation(ref, context["sources"])
            if "claims" in context:
                require(
                    any(
                        ref["source"] == allowed["source"]
                        and allowed["start"] <= ref["start"] <= ref["end"] <= allowed["end"]
                        for allowed in context["claims"][0]["citations"]
                    ),
                    "Evidence outside authorized claim lines",
                )
        for ref in array(row["submission"], empty=True):
            citation(ref, answer_sources)
        if "omitted_claim" in row:
            require(
                row["decision"] == "violated"
                and not row["submission"]
                and bool(context.get("claims"))
                and row["omitted_claim"] == context["claims"][0]["id"],
                "An omission must name the missing atomic claim",
            )
        if row["decision"] == "violated":
            require(
                bool(row["evidence"]) and (bool(row["submission"]) or "omitted_claim" in row),
                "A negative judgment needs evidence and a contradiction or explicit omission",
            )
        if row["decision"] == "satisfied":
            require(
                bool(row["evidence"]) and bool(row["submission"]),
                "A positive content judgment needs both source and actual-submission citations",
            )
    return value


def judge_packets(context: Record) -> list[Record]:
    """Materialize one independent, evidence-limited input per criterion and claim."""
    if "claims" not in context:
        # Low-level callers can supply an already isolated, single-criterion input.
        require(len(context["criterion_ids"]) == 1, "Unscoped Judge input")
        return [{"evaluation_id": context["input_id"], **context}]
    claims = {item["id"]: item for item in context["claims"]}
    packets = []
    for criterion in context["criteria"]:
        key = criterion["id"]
        for claim_id in criterion["claim_ids"]:
            claim = claims[claim_id]
            sources = {}
            for ref in claim["citations"]:
                name = ref["source"]
                lines = context["sources"][name]["text"].splitlines()
                # Keep source line numbers stable while withholding unrelated lines and metadata.
                view = sources.setdefault(name, [""] * len(lines))
                start, end = ref["start"] - 1, ref["end"]
                view[start:end] = lines[start:end]
            config = {}
            checks = context["config"].get("checks", {})
            if key in checks:
                config["checks"] = {key: checks[key]}
            options = context["config"].get("alternatives", {})
            if claim_id in options:
                config["alternatives"] = {
                    claim_id: [text(item) for item in array(options[claim_id])]
                }
            packet = {
                "evaluation_id": context["evaluation_id"] + ":claim:" + digest([key, claim_id]),
                "criterion_ids": [key],
                "criteria": [{**criterion, "claim_ids": [claim_id]}],
                "claims": [claim],
                "sources": {k: {"text": "\n".join(v)} for k, v in sources.items()},
                "submission": context["submission"],
                "config": config,
            }
            packet["input_id"] = digest([context["input_id"], packet])
            packets.append(packet)
    return packets


def judge_context(body: Record, submission: Record, input_id: str, evaluation_id: str) -> Record:
    # Exclude initial artifacts, tool output and the rest of the task from model requests.
    baseline = initial_files(body)
    submitted_files = {k: v for k, v in submission["files"].items() if v != baseline.get(k)}
    return {
        "input_id": input_id,
        "evaluation_id": evaluation_id,
        "criteria": body["criteria"],
        "claims": body["claims"],
        "sources": body["sources"],
        "submission": {"answer": submission["answer"], "files": submitted_files},
        "config": body["evaluator"]["config"],
    }


def combine_judgments(packets: list[Record], recorded: Record, versions: Record) -> Record:
    require(set(recorded) == {p["evaluation_id"] for p in packets}, "Incomplete Judge calls")
    decisions: dict[str, list[str]] = {}
    for packet in packets:
        panel = obj(recorded[packet["evaluation_id"]])
        require(set(panel) == set(versions) and len(panel) == 2, "Judge panel binding changed")
        key = packet["criterion_ids"][0]
        choices = {
            validate_judgment(value, packet)["criteria"][key]["decision"]
            for value in panel.values()
        }
        decisions.setdefault(key, []).append(
            choices.pop() if len(choices) == 1 else "not_decidable"
        )
    criteria = {}
    for key, values in decisions.items():
        verdict = (
            "violated"
            if "violated" in values
            else "not_decidable"
            if "not_decidable" in values
            else "satisfied"
        )
        criteria[key] = {
            "decision": verdict,
            "reason": "Two independent verdicts per mandatory claim",
        }
    return criteria


class TwoJudges(Evaluator):
    evaluator_id = "builtin/two-judges-v1"

    def __init__(
        self,
        judges: Mapping[str, Callable[[Record], Record]],
        *,
        versions: Mapping[str, str],
        mode: str = "model",
    ):
        require(
            len(judges) == 2 and set(judges) == set(versions), "Two pinned Judge roles required"
        )
        require(
            all(name and callable(handler) for name, handler in judges.items()),
            "Judge roles need callable host adapters",
        )
        require(
            all(isinstance(v, str) and v for v in versions.values()), "Judge version pins required"
        )
        self.judges = dict(judges)
        self.versions = dict(versions)
        require(mode in {"model", "synthetic"}, "Judge mode must be explicit")
        self.mode = mode

    def binding(self) -> Record:
        return {**super().binding(), "judges": self.versions, "execution_kind": self.mode}

    def evaluate(self, context: Record) -> Record:
        packets = judge_packets(context)
        recorded = {}
        for packet in packets:
            panel = {}
            for role, judge in self.judges.items():
                if self.mode == "model":
                    require(self.store is not None, "Model Judges require a durable study ledger")
                    captured = self.store.call_role(
                        packet["evaluation_id"], role, clone(packet), self.binding(), judge
                    )
                else:
                    captured = judge(clone(packet))
                panel[role] = clone(validate_judgment(captured, packet))
            recorded[packet["evaluation_id"]] = panel
        return {
            "criteria": combine_judgments(packets, recorded, self.versions),
            "details": {"judgments": recorded},
        }


def submission(value: Record) -> Record:
    fields(value, ("answer", "files"))
    text(value["answer"], "answer", empty=True)
    assets.validate(value["files"])
    return clone(value)


def missing_stages(body: Record, released: list[str] | None) -> list[str]:
    if released is None:
        return []
    rules = body["interaction"]["policy"]["transitions"]
    return sorted(key for key, rule in rules.items() if rule["required"] and key not in released)


def scope_violations(body: Record, value: Record, released: list[str] | None = None) -> list[str]:
    baseline = (
        initial_files(body)
        if released is None
        else {
            path: file
            for release in body["releases"]
            if release["request_id"] in released
            for path, file in release["files"].items()
        }
    )
    before = {row["path"]: (row["sha256"], row["executable"]) for row in assets.inventory(baseline)}
    after = {
        row["path"]: (row["sha256"], row["executable"]) for row in assets.inventory(value["files"])
    }
    changed = {name for name in set(before) | set(after) if before.get(name) != after.get(name)}
    allowed = body["delivery"]["allowed_paths"]
    return sorted(
        name for name in changed if not any(fnmatch.fnmatchcase(name, rule) for rule in allowed)
    )


def grade(
    draft: Record,
    value: Record,
    evaluator: Evaluator,
    evaluation_id: str,
    *,
    evidence_available: bool = True,
    observations: list[Record] | None = None,
    released: list[str] | None = None,
) -> Record:
    body = checked_draft(draft)
    value = submission(value)
    binding = evaluator.binding()
    require(binding["id"] == body["evaluator"]["id"], "Wrong evaluator for this frozen design")
    require(type(evidence_available) is bool, "Evidence condition must be host-controlled boolean")
    condition = "complete" if evidence_available else "withheld"
    input_id = digest(
        {
            "draft": draft["id"],
            "submission": value,
            "condition": condition,
            "evaluation_id": text(evaluation_id),
            "observations": observations or [],
            **({"released": released} if released is not None else {}),
        }
    )
    ids = [row["id"] for row in body["criteria"]]
    context = {
        "input_id": input_id,
        "evaluation_id": evaluation_id,
        "criterion_ids": ids,
        "criteria": body["criteria"],
        "requirements": body["requirements"],
        "claims": body["claims"],
        "sources": body["sources"] if evidence_available else {},
        "submission": value,
        "config": body["evaluator"]["config"],
        "observations": observations or [],
    }
    violations = scope_violations(body, value, released)
    result = {"criteria": {}, "details": {}}
    if not evidence_available:
        result["criteria"] = {
            key: {
                "decision": "not_decidable",
                "reason": "Required source evidence is actually withheld",
            }
            for key in ids
        }
    else:
        try:
            if binding["id"] == TwoJudges.evaluator_id:
                context = judge_context(body, value, input_id, evaluation_id)
            result = evaluator.evaluate(clone(context))
        except InfrastructureError as error:
            result = {
                "criteria": {},
                "details": {
                    "infrastructure_error": str(error),
                    "infrastructure_evidence": error.evidence,
                },
            }
    fields(result, ("criteria", "details"))
    obj(result["details"])
    if "infrastructure_error" in result["details"]:
        require(not result["criteria"], "Infrastructure failure must not claim task decisions")
        outcome = "INFRA_ERROR"
    else:
        for row in obj(result["criteria"]).values():
            fields(row, ("decision", "reason"))
            text(row["reason"])
        outcome = aggregate(result["criteria"], ids)
        if violations or missing_stages(body, released):
            outcome = "UNSOLVED"
    return seal(
        GRADE_SCHEMA,
        {
            "draft_id": draft["id"],
            "evaluation_id": evaluation_id,
            "input_id": input_id,
            "submission_id": digest(value),
            "condition": condition,
            "evaluator": binding,
            "criteria": result["criteria"],
            "details": result["details"],
            "scope_violations": violations,
            **({"missing_stages": missing_stages(body, released)} if released is not None else {}),
            "outcome": outcome,
            "observations": observations or [],
        },
    )


def verify_grade(
    record: Record,
    draft: Record,
    value: Record,
    binding: Record,
    evaluation_id: str,
    evidence_available: bool,
    *,
    released: list[str] | None = None,
) -> Record:
    row = unseal(record, GRADE_SCHEMA)
    fields(
        row,
        (
            "draft_id",
            "evaluation_id",
            "input_id",
            "submission_id",
            "condition",
            "evaluator",
            "criteria",
            "details",
            "scope_violations",
            *(("missing_stages",) if released is not None else ()),
            "outcome",
            "observations",
        ),
    )
    body = checked_draft(draft)
    value = submission(value)
    condition = "complete" if evidence_available else "withheld"
    expected = digest(
        {
            "draft": draft["id"],
            "submission": value,
            "condition": condition,
            "evaluation_id": evaluation_id,
            "observations": row["observations"],
            **({"released": released} if released is not None else {}),
        }
    )
    require(
        row["draft_id"] == draft["id"]
        and row["evaluator"] == binding
        and row["evaluation_id"] == evaluation_id
        and row["input_id"] == expected
        and row["submission_id"] == digest(value)
        and row["condition"] == condition,
        "Saved grade does not bind the actual design, answer, condition and role identity",
    )
    require(
        row["scope_violations"] == scope_violations(body, value, released),
        "Changed scope accounting",
    )
    require(
        row.get("missing_stages", []) == missing_stages(body, released),
        "Changed policy obligations",
    )
    if row["outcome"] == "INFRA_ERROR":
        require(
            not row["criteria"] and bool(row["details"].get("infrastructure_error")),
            "Unexplained infrastructure outcome",
        )
    else:
        for decision_row in obj(row["criteria"]).values():
            fields(decision_row, ("decision", "reason"))
            text(decision_row["reason"])
        expected_outcome = aggregate(row["criteria"], [c["id"] for c in body["criteria"]])
        if row["scope_violations"] or row.get("missing_stages", []):
            expected_outcome = "UNSOLVED"
        require(row["outcome"] == expected_outcome, "Changed aggregate verdict")
        context = {
            "input_id": expected,
            "criterion_ids": [c["id"] for c in body["criteria"]],
            "sources": body["sources"],
            "submission": value,
            "config": body["evaluator"]["config"],
        }
        if not evidence_available:
            require(
                all(item["decision"] == "not_decidable" for item in row["criteria"].values()),
                "Withheld source cannot establish conclusive criteria",
            )
        elif binding["id"] in {JsonFields.evaluator_id, FileAssertions.evaluator_id}:
            replay = JsonFields() if binding["id"] == JsonFields.evaluator_id else FileAssertions()
            require(
                replay.evaluate(context)["criteria"] == row["criteria"],
                "Deterministic calibration does not replay",
            )
        elif binding["id"] == TwoJudges.evaluator_id:
            recorded = fields(row["details"], ("judgments",))["judgments"]
            packets = judge_packets(judge_context(body, value, expected, evaluation_id))
            require(
                row["criteria"] == combine_judgments(packets, recorded, binding["judges"]),
                "Changed two-Judge aggregation",
            )
        elif binding["id"] == NativeCommands.evaluator_id:
            config = body["evaluator"]["config"]
            observations = obj(row["details"], ("native_observations",))["native_observations"]
            require(
                set(observations) == set(context["criterion_ids"]), "Native evidence is incomplete"
            )
            containers = set()
            for key, result in observations.items():
                check = config["checks"][key]
                require(
                    result["argv"] == check["argv"]
                    and result["submission_id"] == digest(value)
                    and result["evaluator_files_id"] == digest(config["evaluator_files"])
                    and result["evaluation_id"] == evaluation_id,
                    "Native result belongs to another command, submission or evaluation",
                )
                require(
                    result["container_id"] not in containers,
                    "Native controls reused a container receipt",
                )
                containers.add(result["container_id"])
                if config["image"].startswith("sha256:"):
                    require(result["image_id"] == config["image"], "Native image identity mismatch")
                for stream in ("stdout", "stderr"):
                    raw = base64.b64decode(result[stream + "_base64"], validate=True)
                    require(
                        byte_digest(raw) == result[stream + "_sha256"]
                        and raw.decode("utf-8", errors="replace") == result[stream],
                        "Native output capture changed",
                    )
                witness = result["isolation_witness"]
                require(
                    witness["image_id"] == result["image_id"]
                    and witness["user"] == "65534:65534"
                    and witness["network"] == "none"
                    and witness["read_only_root"] is True
                    and witness["privileged"] is False
                    and "ALL" in witness["cap_drop"]
                    and not witness["cap_add"]
                    and any(
                        item in {"no-new-privileges", "no-new-privileges:true"}
                        for item in witness["security_options"]
                    )
                    and witness["bind_readonly"] == {"/submission": True, "/evaluator": True}
                    and witness["pids_limit"] == 128
                    and witness["nano_cpus"] == 1_000_000_000
                    and witness["memory"] == witness["memory_swap"] == 512 * 1024**2
                    and witness["tmpfs"] == {"/tmp": "rw,nosuid,nodev,size=128m"},
                    "Saved native isolation facts do not satisfy the calibrated profile",
                )
                require(
                    result["exit_code"] in check["pass_codes"] + check["fail_codes"],
                    "Unclassified native exit in saved grade",
                )
                expected_decision = (
                    "satisfied" if result["exit_code"] in check["pass_codes"] else "violated"
                )
                require(
                    row["criteria"][key]["decision"] == expected_decision,
                    "Native decision differs from the actual captured exit",
                )
        elif binding["id"] == "builtin/python-behavior-v1":
            from .native_behavior import replay

            require(
                replay(body, value, row["details"]) == row["criteria"],
                "Native behavior verdict does not replay from captured return data",
            )
    return row

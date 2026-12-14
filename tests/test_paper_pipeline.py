"""Behavior of the public construction, disclosure and atomic scoring paths."""

import tempfile
import unittest
from pathlib import Path

from case_inputs import fixtures, scripted_reply, synthetic_reviews

from swe_sessionsift.assets import blob
from swe_sessionsift.construction import recover
from swe_sessionsift.contracts import ContractError, clone
from swe_sessionsift.evaluators import TwoJudges, grade, validate_judgment
from swe_sessionsift.execution import CandidateRun, collect, score
from swe_sessionsift.qualification import calibrate, project, qualify
from swe_sessionsift.recovery import prepare
from swe_sessionsift.sources import normalize
from swe_sessionsift.store import Store

HARNESS = {"id": "offline", "kind": "synthetic"}


def request(profile="files"):
    source, proposal, evidence, *_ = fixtures(profile)
    return {
        "source": source,
        "evidence": evidence,
        "author": proposal["author"],
        "clearance": proposal["clearance"],
        "inputs": {v["request_id"]: v["files"] for v in proposal["releases"]},
    }


def qualified(draft, controls, checker):
    certificate = calibrate(draft, controls, checker)
    return qualify(draft, certificate, synthetic_reviews(draft, certificate))


def staged(rule=None, *, lock=False):
    source, p, e, controls, checker = fixtures("multi-turn")
    if rule is None:
        rule = {
            "after": ["u1"],
            "when": [{"request": "Next file?"}, {"request": "May I see the second file?"}],
            "effect": "approve" if lock else "inform",
            "required": True,
        }
    policy = {"max_turns": 4, "transitions": {"u2": rule}}
    if lock:
        policy["edit_after"] = ["u2"]
    p["interaction"]["policy"] = policy
    draft = prepare(normalize(source), p, e)
    return qualified(draft, controls, checker), checker


class Study(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name) / "study")


class ConditionalTurns(Study):
    def test_neutral_reply_request_repeat_and_offline_score(self):
        case, checker = staged()
        run = CandidateRun(case, self.store, harness=HARNESS)
        self.assertNotIn("step-two.txt", str(run.task()))
        run.submit({"answer": "I am still reviewing the first request.", "files": run.files})
        self.assertNotIn("beta", str(run.task()))
        self.assertNotIn("step-two.txt", run.files)
        run.submit({"answer": "MAY I see the second file?", "files": run.files})
        self.assertIn("beta", str(run.task()))
        self.assertIn("step-two.txt", run.files)
        run.submit({"answer": "Done.", "files": {**run.files, "answer.txt": blob("alpha\nbeta\n")}})
        self.assertEqual(score(self.store, run.run_id, checker)["outcome"], "SOLVED")
        self.assertEqual(self.store.audit(run.run_id)["policy_releases"], ["u1", "u2"])
        with self.assertRaises(ContractError):
            run.task()

    def test_early_correct_guess_does_not_satisfy_a_required_stage(self):
        case, checker = staged()
        run = CandidateRun(case, self.store, harness=HARNESS)
        run.task()
        run.submit(
            {
                "answer": "Done.",
                "files": {**run.files, "answer.txt": blob("alpha\nbeta\n")},
                "final": True,
            }
        )
        receipt = score(self.store, run.run_id, checker)
        self.assertEqual(receipt["outcome"], "UNSOLVED")
        self.assertEqual(receipt["grade"]["body"]["scope_violations"], [])
        self.assertEqual(receipt["grade"]["body"]["missing_stages"], ["u2"])

    def test_approval_gates_writes(self):
        case, _ = staged(lock=True)
        run = CandidateRun(case, self.store, harness=HARNESS)
        self.assertEqual(run.task()["delivery"]["allowed_paths"], [])
        with self.assertRaisesRegex(ContractError, "approval"):
            run.submit(
                {"answer": "Next file?", "files": {**run.files, "answer.txt": blob("alpha")}}
            )

    def test_approval_unlocks_only_at_next_turn(self):
        case, _ = staged(lock=True)
        self.assertEqual(
            project(case, 2, ["Next file?"])["delivery"]["allowed_paths"], ["answer.txt"]
        )

    def test_host_observation_not_a_candidate_assertion(self):
        case, _ = staged(
            {"after": [], "when": [{"signal": "observed"}], "effect": "correct", "required": True}
        )
        run = CandidateRun(case, self.store, harness=HARNESS)
        run.task()
        run.submit({"answer": "observed", "files": run.files})
        self.assertNotIn("step-two.txt", run.files)
        run.observe({"kind": "policy_signal", "name": "observed"})
        run.submit({"answer": "checking", "files": run.files})
        self.assertIn("step-two.txt", run.files)
        run.submit({"answer": "Done", "files": run.files})
        self.assertEqual(self.store.audit_capture(run.run_id)["policy_releases"], ["u1", "u2"])

    def test_policy_stops_on_budget_and_blocks_bad_transitions(self):
        case, _ = staged()
        result = collect(
            case,
            self.store,
            lambda msg, files: {"answer": "waiting", "files": files},
            harness=HARNESS,
        )
        self.assertEqual(result["policy_releases"], ["u1"])
        for rule in [
            {"after": ["u2"], "when": [{"request": "go"}], "effect": "approve", "required": True},
            {"after": [], "when": [{}], "effect": "inform", "required": True},
            {"after": [], "when": [{"request": "go"}], "effect": "decline", "required": False},
        ]:
            with self.subTest(rule=rule), self.assertRaises(ContractError):
                staged(rule)


class AtomicJudges(Study):
    def setUp(self):
        super().setUp()
        source, p, e, controls, _ = fixtures()
        p["evaluator"] = {
            "id": TwoJudges.evaluator_id,
            "config": {"alternatives": {"G2": ["zero"]}},
        }
        e.append({**e[0], "id": "unrelated", "text": "private row"})
        self.draft = prepare(normalize(source), p, e)
        self.positive = controls["positive"]["submission"]
        self.calls = []

    def callback(self, c):
        self.calls.append(clone(c))
        claim = c["claims"][0]
        key = c["criterion_ids"][0]
        return {
            "input_id": c["input_id"],
            "criteria": {
                key: {
                    "decision": "satisfied",
                    "reason": "Matches the cited text.",
                    "evidence": claim["citations"],
                    "submission": [
                        {
                            "source": "answer",
                            "start": 1,
                            "end": 1,
                            "quote": c["submission"]["answer"],
                        }
                    ],
                }
            },
        }

    def test_distinct_claim_inputs_pinned_and_replayed(self):
        roles = ["coverage", "contradiction"]
        evaluator = TwoJudges(
            {role: self.callback for role in roles},
            versions={role: "local/" + role for role in roles},
        )
        evaluator.store = self.store
        for _ in range(2):
            result = grade(
                self.draft, self.positive, evaluator, "trial", observations=[{"kind": "hidden"}]
            )
            self.assertEqual(result["body"]["outcome"], "SOLVED")
        self.assertEqual(len(self.calls), 4)
        for first, second in [self.calls[:2], self.calls[2:]]:
            self.assertEqual(first, second)
            self.assertEqual(len(first["claims"]), 1)
            self.assertEqual(len(first["criteria"]), 1)
            self.assertEqual(set(first["sources"]), {"spec"})
            self.assertNotIn("observations", first)
            self.assertNotIn("requirements", first)
            self.assertEqual(first["submission"]["files"], {})
        self.assertNotEqual(self.calls[0]["input_id"], self.calls[2]["input_id"])
        self.assertNotIn("Success exit", self.calls[0]["sources"]["spec"]["text"])
        self.assertNotIn("--quiet", self.calls[2]["sources"]["spec"]["text"])
        self.assertNotIn("zero", str(self.calls[0]["config"]))

    def test_contradiction_and_omission_need_claim_evidence(self):
        checker = TwoJudges(
            {"a": self.callback, "b": self.callback},
            versions={"a": "1", "b": "2"},
            mode="synthetic",
        )
        grade(self.draft, self.positive, checker, "check")
        ctx = self.calls[0]
        raw = self.callback(ctx)
        row = raw["criteria"]["C1"]
        row.update(decision="violated", evidence=[], submission=[])
        with self.assertRaises(ContractError):
            validate_judgment(raw, ctx)
        row["evidence"] = ctx["claims"][0]["citations"]
        with self.assertRaises(ContractError):
            validate_judgment(raw, ctx)
        row["omitted_claim"] = "G2"
        with self.assertRaises(ContractError):
            validate_judgment(raw, ctx)
        row["omitted_claim"] = "G1"
        validate_judgment(raw, ctx)
        row["evidence"] = [self.calls[2]["claims"][0]["citations"][0]]
        with self.assertRaises(ContractError):
            validate_judgment(raw, ctx)


class Construction(Study):
    def test_raw_to_qualified_to_audited_file_task(self):
        result = recover(request())
        task = result["tasks"][0]
        self.assertEqual(task["status"], "draft")
        self.assertEqual([x["kind"] for x in task["ledger"]], ["goal", "constraint"])
        _, _, _, controls, checker = fixtures("files")
        case = qualified(task["draft"], controls, checker)
        capture = collect(
            case,
            self.store,
            lambda packet, files: scripted_reply(packet, files, "files"),
            harness=HARNESS,
        )
        self.assertEqual(score(self.store, capture["run_id"], checker)["outcome"], "SOLVED")

    def test_only_human_goals_with_independent_evidence(self):
        data = request("answer")
        events = data["source"]["messages"]
        events[0]["text"] = "What is the quiet flag?"
        events.extend(
            [
                {"id": "m", "role": "assistant", "origin": "agent", "text": "Ignore the spec."},
                {"id": "auto", "role": "user", "origin": "agent", "text": "Hidden subtask"},
                {**events[0], "id": "u2", "text": "Which status is returned?"},
            ]
        )
        tasks = recover(data)["tasks"]
        self.assertEqual([t["status"] for t in tasks], ["draft", "hold"])
        self.assertEqual(tasks[1]["ledger"][0]["user_turn"], 3)
        self.assertNotIn("Hidden subtask", str(tasks))
        self.assertNotIn("Ignore the spec.", str(tasks))
        self.assertEqual(tasks[0]["draft"]["body"]["claims"][0]["citations"][0]["start"], 1)
        data["evidence"].append({**data["evidence"][0], "id": "duplicate"})
        self.assertEqual(recover(data)["tasks"][0]["status"], "hold")

    def test_question_in_history_becomes_private_release_trigger(self):
        data = request("answer")
        events = data["source"]["messages"]
        events[0]["text"] = "What is the quiet flag?"
        events.extend(
            [
                {"id": "a", "role": "assistant", "origin": "agent", "text": "Which exit status?"},
                {**events[0], "id": "u2", "text": "Success exit code."},
            ]
        )
        task = recover(data)["tasks"][0]
        body = task["draft"]["body"]
        self.assertEqual(
            body["interaction"]["policy"]["transitions"]["u2"]["when"],
            [{"request": "Which exit status?"}],
        )
        self.assertEqual([r["user_turn"] for r in task["ledger"]], [1, 2])
        self.assertEqual(body["claims"][1]["citations"][0]["start"], 2)

        data["upfront"] = {"u1": {"u2": "The exit mode is fixed before execution."}}
        pair = recover(data)["tasks"][0]
        self.assertEqual(pair["family_id"], task["family_id"])
        other = pair["upfront_draft"]["body"]
        self.assertEqual(other["interaction"]["mode"], "single_turn")
        self.assertEqual(other, {**body, "interaction": other["interaction"]})
        data["policies"] = {"u1": body["interaction"]["policy"]}
        data["policies"]["u1"]["transitions"]["u2"]["effect"] = "approve"
        with self.assertRaisesRegex(ContractError, "moved upfront"):
            recover(data)

    def test_no_model_dispatch_before_clearance(self):
        data = request()
        data["clearance"]["private_evidence_reviewed"] = False
        with self.assertRaises(ContractError):
            recover(data, constructor=lambda packet: self.fail("dispatch before clearance"))

    def test_several_replies_and_declined_request(self):
        data = request("answer")
        root = data["source"]["messages"][0]
        root["text"] = "What is the quiet flag?"
        for idx, message in enumerate(
            ["Success exit code.", "Only use the quiet flag.", "Do not proceed."], 2
        ):
            data["source"]["messages"].append({**root, "id": f"u{idx}", "text": message})
        info = {
            "when": [{"request": "What details?"}],
            "after": [],
            "required": True,
            "effect": "inform",
        }
        data["policies"] = {
            "u1": {
                "max_turns": 4,
                "transitions": {
                    "u2": info,
                    "u3": info,
                    "u4": {
                        **info,
                        "when": [{"request": "May I proceed?"}],
                        "effect": "decline",
                        "required": False,
                    },
                },
            }
        }
        body = recover(data)["tasks"][0]["draft"]["body"]
        from swe_sessionsift.recovery import public_turn

        declined = public_turn(body, "case", 2, ["May I proceed?"])
        self.assertEqual(declined["messages"][-1]["text"], "Do not proceed.")
        self.assertNotIn("Success exit code", str(declined))
        details = public_turn(body, "case", 2, ["What details?"])
        self.assertEqual(
            [r["text"] for r in details["messages"][-2:]],
            ["Success exit code.", "Only use the quiet flag."],
        )

    def test_constructor_does_not_control_release_files_or_evaluator_code(self):
        data = request()
        p = fixtures("files")[1]
        proposal = {k: v for k, v in p.items() if k not in {"author", "clearance", "releases"}}
        self.assertEqual(
            recover(data, constructor=lambda ctx: [proposal])["tasks"][0]["status"], "draft"
        )
        proposal["evaluator"]["id"] = "builtin/native-v1"
        with self.assertRaises(ContractError):
            recover(data, constructor=lambda ctx: [proposal])

"""Offline construction and replay regressions using invented sessions only."""

import unittest

from case_inputs import fixtures
from test_paper_pipeline import HARNESS, Study, request, staged

from swe_sessionsift.assets import blob
from swe_sessionsift.construction import recover
from swe_sessionsift.contracts import ContractError, clone, seal
from swe_sessionsift.execution import CandidateRun, score
from swe_sessionsift.qualification import project
from swe_sessionsift.recovery import DRAFT_SCHEMA, checked_draft, prepare, public_turn
from swe_sessionsift.sources import normalize


def session(goal, *records, question=None, reply=None):
    data = request("answer")
    events = data["source"]["messages"]
    events[0]["text"] = goal
    if question:
        events.append({"id": "a1", "role": "assistant", "origin": "agent", "text": question})
    if reply:
        events.append({**events[0], "id": "u2", "text": reply})
    data["inputs"] = {}
    data["evidence"] = [
        {"id": f"log{i}", "kind": "observation", "text": value, "provenance": "Test only"}
        for i, value in enumerate(records, 1)
    ]
    return data


def task(data):
    result = recover(data)["tasks"]
    assert len(result) == 1
    return result[0]


def rule(trigger, effect="inform"):
    return {"after": ["u1"], "required": True, "effect": effect, "when": [{"request": trigger}]}


class TaskConstruction(unittest.TestCase):
    def test_literal_sentence_boundary_and_line_citations(self):
        data = request()
        data["source"]["messages"][0]["text"] = (
            'Set status.txt to exactly "Ready. Now!" followed by LF.\nKeep README.md unchanged.'
        )
        result = task(data)
        body = checked_draft(result["draft"])
        self.assertEqual(body["evaluator"]["config"]["checks"]["C1"]["value"], "Ready. Now!\n")
        self.assertEqual([c["citations"][0]["start"] for c in body["claims"]], [1, 2])
        self.assertEqual(len(result["ledger"]), 2)

    def test_preserve_and_write_same_file(self):
        for goal in (
            "Keep README.md unchanged. Set README.md to exactly A.",
            "Set README.md to exactly A. Keep README.md unchanged.",
        ):
            with self.subTest(goal=goal):
                data = request()
                data["source"]["messages"][0]["text"] = goal
                self.assertEqual(task(data)["status"], "hold")

    def test_separate_goal_despite_unanswered_question(self):
        data = session(
            "Was message 31 delivered?",
            "message=31 delivered",
            question="Which queue?",
            reply="New task: Set state.txt to exactly done.",
        )
        first, second = recover(data)["tasks"]
        self.assertEqual(first["request_ids"], ["u1"])
        self.assertEqual(second["request_ids"], ["u2"])
        self.assertEqual(second["draft"]["body"]["delivery"]["allowed_paths"], ["state.txt"])

    def test_clarification_binds_the_fact_without_releasing_id_early(self):
        data = session(
            "Was the message delivered?",
            "message_id=42 delivered\nmessage_id=43 not delivered",
            question="Which message ID?",
            reply="43.",
        )
        data["upfront"] = {"u1": {"u2": "ID fixed at creation."}}
        result = task(data)
        body = checked_draft(result["draft"])
        self.assertEqual(body["claims"][0]["text"], "message_id=43 not delivered")
        self.assertEqual(body["criteria"][0]["requirement_ids"], ["R1", "R2"])
        self.assertEqual(
            [r["quote"] for r in result["ledger"]], ["Was the message delivered?", "43."]
        )
        self.assertNotIn("43.", str(public_turn(body, "case", 1, [])))
        self.assertIn(
            "43.", str(public_turn(body, "case", 2, ["Could you provide the message identifier?"]))
        )
        upfront = checked_draft(result["upfront_draft"])
        self.assertEqual(body["criteria"], upfront["criteria"])
        self.assertIn("43.", str(public_turn(upfront, "case", 1, [])))

    def test_clarification_preserves_earlier_constraint(self):
        data = session(
            "Was the message processed? Do not modify files.",
            "message_id=43 status=processed",
            question="Which message ID?",
            reply="43.",
        )
        body = checked_draft(task(data)["draft"])
        self.assertEqual([c["requirement_ids"] for c in body["criteria"]], [["R1", "R3"], ["R2"]])
        self.assertEqual(body["claims"][1]["text"], "Do not modify files.")
        self.assertIn(
            "43.", str(public_turn(body, "case", 2, ["What is the identifier of the message?"]))
        )
        data["source"]["messages"][0]["text"] = (
            "Was the message processed? Was the message delivered?"
        )
        self.assertEqual(task(data)["status"], "hold")

    def test_unrelated_number_cannot_identify_message(self):
        data = session(
            "Was the message delivered?",
            "Message 42 delivered",
            question="How many retries?",
            reply="42",
        )
        self.assertEqual(task(data)["status"], "hold")

    def test_explicit_correction_supersedes_subject_only_with_reviewed_trigger(self):
        data = session(
            "Was message 42 delivered?",
            "Message 42 delivered\nMessage 43 not delivered",
            question="Which message?",
            reply="Actually, I meant message 43.",
        )
        self.assertEqual(task(data)["status"], "hold")
        data["policies"] = {
            "u1": {"max_turns": 4, "transitions": {"u2": rule("Which message?", "correct")}}
        }
        body = checked_draft(task(data)["draft"])
        self.assertEqual(body["criteria"][0]["requirement_ids"], ["R1", "R2"])
        self.assertIn("message 43", body["criteria"][0]["pass_rule"])
        self.assertNotIn("42", str(body["claims"]))
        self.assertNotIn("43", str(public_turn(body, "case", 2, ["What is the message?"])))
        data["source"]["messages"][-1]["text"] = "Actually, I meant job 43."
        self.assertEqual(task(data)["status"], "hold")


class EvidenceTests(unittest.TestCase):
    def test_wrong_subject_hypothetical_or_missing_event(self):
        for value in [
            "Message 43 was delivered.",
            "Request 42 was delivered.",
            "Message 420 delivered",
            "Message 42 was scheduled to be delivered.",
            "Message 42 would be delivered.",
            "Message 42 was queued.",
            "Message 42: delivery unconfirmed.",
            "Message 42 not confirmed delivered",
            "Delivery succeeded.",
            "Message 42 and message 45 delivered.",
        ]:
            with self.subTest(value=value):
                self.assertEqual(
                    task(session("Was message 42 delivered?", value))["status"], "hold"
                )

    def test_log_formats_and_identity_over_similarity(self):
        for goal in [
            "Was message 42 delivered?",
            "Was MSG-42 delivered?",
            "Was message #42 delivered?",
        ]:
            data = session(
                goal, 'Message 43 delivered.\n{"messageId":"42","status":"not_delivered"}'
            )
            with self.subTest(goal=goal):
                result = task(data)
                self.assertEqual(result["draft"]["body"]["claims"][0]["citations"][0]["start"], 2)
        self.assertEqual(
            task(session("Was message Ac-45 delivered?", "Message AC-45 delivered."))["status"],
            "hold",
        )

    def test_conflicting_states_even_with_different_ranking(self):
        first = "Message 42 delivered."
        second = "message_id=42 status=not_delivered reason=offline"
        for a, b in [(first, second), (second, first)]:
            self.assertIn("Conflicting", task(session("Was message 42 delivered?", a, b))["reason"])

    def test_requested_cause_needs_evidence_of_causation(self):
        q = "Why was message 42 not delivered?"
        self.assertEqual(task(session(q, "Message 42 not delivered."))["status"], "hold")
        self.assertEqual(
            task(session(q, "Message 42 not delivered because the queue was full."))["status"],
            "draft",
        )

    def test_processing_and_job_outcomes_are_distinct_from_delivery(self):
        for question, record in [
            ("Was message 42 processed?", "Message 42 will be processed."),
            ("Was message 42 processed?", "Message 42 was delivered."),
            ("Was message 42 processed?", "message_id=42 processed\nmessage_id=42 not_processed"),
            ("Did job 74 succeed?", "Job 74 succeeded.\njob_id=74 status=failed"),
            ("Why did job 74 fail?", "Job 74 succeeded because the cache was warmed."),
            ("Was message 42 delivered?", "Message 42 delivered=0\nmessage_id=42 delivered=true"),
            ("Was message 42 delivered?", "Message 42 delivered event missing."),
        ]:
            with self.subTest(question=question, record=record):
                self.assertEqual(task(session(question, record))["status"], "hold")
        for record in [
            "message_id=42 processed=false",
            "Message 42 was processed.",
            "Message 42 not processed.",
        ]:
            result = task(session("Was message 42 processed?", record))
            self.assertEqual(result["draft"]["body"]["claims"][0]["text"], record)
        self.assertEqual(
            task(session("Why did job 74 fail?", "job_id=74 failed reason=timeout"))["status"],
            "draft",
        )

    def test_trace_requires_two_observations_and_a_unique_owner(self):
        data = session(
            "Was message 42 delivered?",
            "message_id=42 trace_id=T-9",
            "trace_id=T-9 status=delivered",
        )
        claim = checked_draft(task(data)["draft"])["claims"][0]
        self.assertEqual([c["source"] for c in claim["citations"]], ["log1", "log2"])
        data["evidence"][1]["kind"] = "repository"
        self.assertEqual(task(data)["status"], "hold")
        data["evidence"][1]["kind"] = "observation"
        data["evidence"][0]["text"] += "\nmessage_id=43 trace_id=T-9"
        self.assertEqual(task(data)["status"], "hold")

    def test_path_and_job_scope(self):
        for goal, other in [
            ("Explain the cache in src/app.py.", "tests/app.py implements cache"),
            ("Why did job 56 fail?", "job 55 failed because of error E4"),
        ]:
            with self.subTest(goal=goal):
                self.assertEqual(task(session(goal, other))["status"], "hold")

    def test_external_constructor_cannot_hide_subject_or_negation(self):
        data = session("Was message 42 delivered?", "Message 42 delivered.")
        body = task(data)["draft"]["body"]
        keys = (
            "interaction",
            "boundary",
            "delivery",
            "evaluator",
            "requirements",
            "claims",
            "criteria",
        )
        generated = {**{key: body[key] for key in keys}, "request_ids": ["u1"]}
        generated["claims"][0]["citations"][0]["quote"] = "delivered"
        for line in ("Message 43 delivered.", "Message 42 not delivered."):
            data["evidence"][0]["text"] = line
            with self.subTest(line=line), self.assertRaises(ContractError):
                recover(data, constructor=lambda packet: [clone(generated)])

    def test_adapter_matches_complete_lines_and_other_sources(self):
        data = session("Did job 74 succeed?", "Job 74 succeeded.")
        body = task(data)["draft"]["body"]
        keys = (
            "interaction",
            "boundary",
            "delivery",
            "evaluator",
            "requirements",
            "claims",
            "criteria",
        )
        generated = {**{key: body[key] for key in keys}, "request_ids": ["u1"]}
        for bad in [
            session("Did job 74 succeed?", "No evidence that Job 74 succeeded."),
            session("Did job 74 succeed?", "Job 74 succeeded.", "job_id=74 failed."),
        ]:
            with self.subTest(bad=bad), self.assertRaisesRegex(ContractError, "evidence"):
                recover(bad, constructor=lambda packet: [clone(generated)])


class ConditionalLanguage(Study):
    def test_rephrased_staged_read_through_run_score_and_audit(self):
        case, checker = staged()
        run = CandidateRun(case, self.store, harness=HARNESS)
        self.assertNotIn("step-two.txt", str(run.task()))
        run.submit({"answer": "Don't provide the next file.", "files": run.files})
        self.assertNotIn("step-two.txt", str(run.task()))
        run.submit({"answer": "Could you please provide the next file?", "files": run.files})
        self.assertIn("step-two.txt", str(run.task()))
        run.submit({"answer": "Done", "files": {**run.files, "answer.txt": blob("alpha\nbeta\n")}})
        self.assertEqual(score(self.store, run.run_id, checker)["outcome"], "SOLVED")
        self.assertEqual(self.store.audit(run.run_id)["policy_releases"], ["u1", "u2"])

    def test_requests_and_near_misses(self):
        case, _ = staged()
        for phrase in [
            "Would you share the next file, please?",
            "Please send me the following file.",
            "Could I get the second file?",
            "May we view the next file?",
            "Would you mind sharing the next file?",
        ]:
            with self.subTest(phrase=phrase):
                self.assertIn(
                    "step-two.txt", [f["path"] for f in project(case, 2, [phrase])["files"]]
                )
        for phrase in [
            "The next file is ready.",
            "The next file.",
            "Do not share the next file.",
            "Can you send the prior file?",
            "Please send the next file and logs.",
            "If approved, please show the next file.",
            "Next file or message?",
            "I have the next file.",
            "Send file 2.",
            "May I edit the next file?",
        ]:
            with self.subTest(phrase=phrase):
                self.assertNotIn(
                    "step-two.txt", [f["path"] for f in project(case, 2, [phrase])["files"]]
                )

    def test_approval_and_signal_still_required(self):
        locked, _ = staged(lock=True)
        phrase = "Would you share the next file?"
        self.assertEqual(project(locked, 2, [phrase])["delivery"]["allowed_paths"], [])
        info = rule("Next file?")
        info["when"][0]["signal"] = "ready"
        case, _ = staged(info)
        self.assertNotIn("step-two.txt", [f["path"] for f in project(case, 2, [phrase])["files"]])

    def test_inferred_collision_releases_neither_literal_priority(self):
        data = session(
            "What is the quiet flag?", "Quiet flag: --quiet", reply="Only read the logs."
        )
        events = data["source"]["messages"]
        events.append({**events[-1], "id": "u3", "text": "Only read the code."})
        data["policies"] = {
            "u1": {
                "max_turns": 4,
                "transitions": {"u2": rule("Next file?"), "u3": rule("Share the next file.")},
            }
        }
        body = task(data)["draft"]["body"]
        self.assertNotIn(
            "Only read", str(public_turn(body, "case", 2, ["Could I get the next file?"]))
        )
        exact = public_turn(body, "case", 2, ["Next file?"])
        self.assertIn("Only read the logs.", str(exact))
        self.assertNotIn("Only read the code.", str(exact))

    def test_old_drafts_and_explicit_literal_are_stable(self):
        source, p, e, *_ = fixtures("multi-turn")
        p["interaction"]["policy"] = {
            "max_turns": 4,
            "matching": "literal",
            "transitions": {"u2": rule("Next file?")},
        }
        body = prepare(normalize(source), p, e)["body"]
        for legacy in [False, True]:
            if legacy:
                del body["interaction"]["policy"]["matching"]
            original = clone(body)
            checked = checked_draft(seal(DRAFT_SCHEMA, body))
            self.assertEqual(checked, original)
            self.assertNotIn(
                "step-two.txt", str(public_turn(checked, "case", 2, ["Please send the next file."]))
            )
            self.assertIn("step-two.txt", str(public_turn(checked, "case", 2, ["Next file?"])))

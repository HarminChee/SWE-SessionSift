import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from case_inputs import fixtures, scripted_reply, synthetic_reviews

from swe_sessionsift import assets
from swe_sessionsift.contracts import (
    AlreadyClaimedError,
    ContractError,
    clone,
    digest,
    loads,
    seal,
)
from swe_sessionsift.evaluators import (
    InfrastructureError,
    JsonFields,
    TwoJudges,
    grade,
    validate_judgment,
)
from swe_sessionsift.execution import CandidateRun, collect, score
from swe_sessionsift.qualification import calibrate, checked_case, project, qualify
from swe_sessionsift.recovery import DRAFT_SCHEMA, checked_draft, initial_files, prepare
from swe_sessionsift.sources import adapt, anchors, normalize
from swe_sessionsift.store import Store


def example(profile="answer"):
    source, proposal, evidence, controls, evaluator = fixtures(profile)
    session = normalize(source)
    draft = prepare(session, proposal, evidence)
    calibration = calibrate(draft, controls, evaluator)
    case = qualify(draft, calibration, synthetic_reviews(draft, calibration))
    return source, proposal, evidence, controls, evaluator, session, draft, calibration, case


class SourceTests(unittest.TestCase):
    def test_unknown_origin_is_not_a_human_task(self):
        source, proposal, evidence, _, _ = fixtures()
        source["messages"][0]["origin"] = "unknown"
        session = normalize(source)
        self.assertFalse(anchors(session)[0]["human_attested"])
        with self.assertRaises(ContractError):
            prepare(session, proposal, evidence)

    def test_posthoc_native_metadata_is_not_copied(self):
        source = {
            "key": "s",
            "events": [
                {
                    "id": "u",
                    "by": "human",
                    "body": "Original request",
                    "generated_summary": "A hidden historical solution",
                }
            ],
        }
        layout = {
            "session_id": ["key"],
            "events": ["events"],
            "event_id": ["id"],
            "role": ["by"],
            "text": ["body"],
            "roles": {"human": "user"},
            "kind": "synthetic",
            "provenance": "Explicit synthetic mapping",
        }
        session = adapt(source, layout)
        self.assertNotIn("hidden historical", str(session))
        self.assertEqual(session["body"]["messages"][0]["origin"], "unknown")

    def test_duplicate_ids_and_json_keys_rejected(self):
        source, *_ = fixtures()
        source["messages"].append(clone(source["messages"][0]))
        with self.assertRaises(ContractError):
            normalize(source)
        with self.assertRaises(ContractError):
            loads('{"a":1,"a":2}')
        with self.assertRaises(ContractError):
            loads('{"a":NaN}')

    def test_complete_factual_and_normative_grounding(self):
        *_, draft, certificate, case = example()
        self.assertEqual(certificate["body"]["status"], "passed")
        self.assertEqual(checked_case(case)["draft"], draft)

    def test_every_claim_needs_a_check_even_with_full_requirement_coverage(self):
        source, proposal, evidence, *_ = fixtures()
        extra = dict(proposal["claims"][0], id="unbound")
        proposal["claims"].append(extra)
        with self.assertRaisesRegex(ContractError, "Uncovered acceptance claim"):
            prepare(normalize(source), proposal, evidence)
        proposal["criteria"][0]["claim_ids"].append(extra["id"])
        checked_draft(prepare(normalize(source), proposal, evidence))

    def test_requests_are_not_factual_baseline_evidence(self):
        source, proposal, evidence, *_ = fixtures()
        proposal["claims"][0]["citations"] = [
            {
                "source": "event:u1",
                "start": 1,
                "end": 1,
                "quote": "quiet flag",
            }
        ]
        with self.assertRaises(ContractError):
            prepare(normalize(source), proposal, evidence)

    def test_resealed_invalid_draft_is_still_rejected(self):
        *_, draft, _, _ = example()
        changed = clone(draft["body"])
        changed["requirements"][0]["quote"] = "Invented user requirement"
        with self.assertRaises(ContractError):
            checked_draft(seal(DRAFT_SCHEMA, changed))

    def test_citation_bounds_and_actual_quote(self):
        source, proposal, evidence, *_ = fixtures()
        proposal["claims"][0]["citations"][0]["end"] = 99
        with self.assertRaises(ContractError):
            prepare(normalize(source), proposal, evidence)

    def test_role_and_coverage_not_inferred(self):
        source, proposal, evidence, *_ = fixtures()
        source["messages"][0]["role"] = "assistant"
        with self.assertRaises(ContractError):
            prepare(normalize(source), proposal, evidence)
        source["messages"][0]["role"] = "user"
        proposal["criteria"] = proposal["criteria"][:1]
        with self.assertRaises(ContractError):
            prepare(normalize(source), proposal, evidence)

    def test_privacy_hold_is_not_silent_redaction(self):
        source, proposal, evidence, *_ = fixtures()
        original = source["messages"][0]["text"]
        source["messages"][0]["text"] += " Read /home/example-owner/private.txt."
        with self.assertRaises(ContractError):
            prepare(normalize(source), proposal, evidence)
        self.assertTrue(source["messages"][0]["text"].startswith(original))


class CalibrationTests(unittest.TestCase):
    def test_infrastructure_stops_calibration_without_spending_later_roles(self):
        calls = []

        class Offline(JsonFields):
            def evaluate(self, context):
                calls.append(context["evaluation_id"])
                raise InfrastructureError(
                    "Synthetic unavailable runtime", {"observed": "unavailable"}
                )

        source, proposal, evidence, controls, _ = fixtures()
        draft = prepare(normalize(source), proposal, evidence)
        certificate = calibrate(draft, controls, Offline())
        self.assertEqual(certificate["body"]["status"], "blocked_infrastructure")
        self.assertEqual(len(calls), 1)
        self.assertIsNone(certificate["body"]["records"]["equivalent"]["grade"])
        self.assertEqual(
            certificate["body"]["records"]["positive"]["grade"]["body"]["details"][
                "infrastructure_evidence"
            ],
            {"observed": "unavailable"},
        )

    def test_json_field_equality_is_recursively_type_sensitive(self):
        evaluator = JsonFields()
        context = {
            "criterion_ids": ["C"],
            "config": {
                "checks": {
                    "C": {"field": "value", "equals": {"nested": [1]}},
                }
            },
            "submission": {"answer": '{"value":{"nested":[true]}}', "files": {}},
        }
        self.assertEqual(evaluator.evaluate(context)["criteria"]["C"]["decision"], "violated")

    def test_six_actual_conditions_and_equivalence(self):
        *_, certificate, _ = example()
        rows = certificate["body"]["records"]
        self.assertEqual(rows["equivalent"]["grade"]["body"]["outcome"], "SOLVED")
        self.assertEqual(rows["missing_evidence"]["grade"]["body"]["outcome"], "NOT_EVALUABLE")
        self.assertEqual(rows["no_op"]["grade"]["body"]["outcome"], "UNSOLVED")
        self.assertNotEqual(
            rows["positive"]["grade"]["body"]["input_id"],
            rows["missing_evidence"]["grade"]["body"]["input_id"],
        )

    def test_failed_controls_cannot_qualify(self):
        source, proposal, evidence, controls, evaluator = fixtures()
        controls["wrong"]["submission"]["answer"] = '{"flag":"--quiet","exit_code":0}\n'
        draft = prepare(normalize(source), proposal, evidence)
        certificate = calibrate(draft, controls, evaluator)
        self.assertEqual(certificate["body"]["status"], "rejected")
        with self.assertRaises(ContractError):
            qualify(draft, certificate, synthetic_reviews(draft, certificate))

    def test_distinct_reviewers_and_exact_inputs(self):
        *_, draft, certificate, _ = example()
        reviews = synthetic_reviews(draft, certificate)
        reviews[1]["reviewer"] = reviews[0]["reviewer"]
        with self.assertRaises(ContractError):
            qualify(draft, certificate, reviews)
        reviews = synthetic_reviews(draft, certificate)
        reviews[0]["input_id"] = "unbound"
        with self.assertRaises(ContractError):
            qualify(draft, certificate, reviews)

    def test_saved_deterministic_opinion_cannot_be_relabelled(self):
        *_, draft, certificate, _ = example()
        altered = clone(certificate["body"])
        record = altered["records"]["wrong"]["grade"]
        record["body"]["criteria"]["C1"]["decision"] = "satisfied"
        record["body"]["outcome"] = "SOLVED"
        altered["records"]["wrong"]["grade"] = seal(record["schema"], record["body"])
        with self.assertRaises(ContractError):
            qualify(draft, seal(certificate["schema"], altered), [])

    def test_infrastructure_is_not_an_incorrect_answer(self):
        class Broken(JsonFields):
            def evaluate(self, context):
                raise InfrastructureError("Synthetic unavailable transport")

        *_, draft, _, _ = example()
        value = {"answer": "anything", "files": initial_files(draft["body"])}
        result = grade(draft, value, Broken(), "test:infra")
        self.assertEqual(result["body"]["outcome"], "INFRA_ERROR")
        self.assertFalse(result["body"]["criteria"])

    def test_actual_answer_citations_required_for_judges(self):
        context = {
            "input_id": "input",
            "criterion_ids": ["C"],
            "sources": {"s": {"text": "A fact"}},
            "submission": {"answer": "I do not know", "files": {}},
        }
        value = {
            "input_id": "input",
            "criteria": {
                "C": {
                    "decision": "satisfied",
                    "reason": "Claimed coverage",
                    "evidence": [{"source": "s", "start": 1, "end": 1, "quote": "A fact"}],
                    "submission": [{"source": "answer", "start": 1, "end": 1, "quote": "A fact"}],
                }
            },
        }
        with self.assertRaises(ContractError):
            validate_judgment(value, context)

    def test_two_judge_disagreement_is_not_decidable(self):
        context = {
            "input_id": "input",
            "criterion_ids": ["C"],
            "sources": {"s": {"text": "fact"}},
            "submission": {"answer": "fact", "files": {}},
        }

        def response(value):
            return lambda data: {
                "input_id": data["input_id"],
                "criteria": {
                    "C": {
                        "decision": value,
                        "reason": "Synthetic judgment",
                        "evidence": [{"source": "s", "start": 1, "end": 1, "quote": "fact"}],
                        "submission": [{"source": "answer", "start": 1, "end": 1, "quote": "fact"}],
                    }
                },
            }

        checker = TwoJudges(
            {"a": response("satisfied"), "b": response("violated")},
            versions={"a": "fixture/1", "b": "fixture/1"},
            mode="synthetic",
        )
        self.assertEqual(checker.evaluate(context)["criteria"]["C"]["decision"], "not_decidable")


class ExecutionTests(unittest.TestCase):
    def test_all_offline_profiles_end_to_end(self):
        for profile in ("answer", "files", "multi-turn"):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as temporary:
                *_, evaluator, _, _, _, case = example(profile)
                store = Store(Path(temporary) / "study")
                result = collect(
                    case,
                    store,
                    lambda packet, files: scripted_reply(packet, files, profile),
                    harness={"id": "test", "kind": "synthetic", "version": "1"},
                )
                scored = score(store, result["run_id"], evaluator)
                self.assertEqual(scored["outcome"], "SOLVED")
                self.assertEqual(store.audit(result["run_id"])["status"], "score_verified")

    def test_future_request_and_input_are_not_visible(self):
        *_, case = example("multi-turn")
        visible = project(case)
        self.assertNotIn("beta", str(visible))
        self.assertNotIn("step-two", str(visible))
        self.assertNotIn("criteria", visible)
        self.assertNotIn("sources", visible)

    def test_once_only_under_concurrency(self):
        *_, case = example()
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")

            def attempt(_):
                try:
                    return store.claim(case, {"id": "test", "kind": "synthetic", "version": "1"})
                except AlreadyClaimedError:
                    return "blocked"

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(attempt, range(4)))
            self.assertEqual(results.count("blocked"), 3)

    def test_scoring_cannot_reopen_for_same_or_changed_answer(self):
        *_, evaluator, _, _, _, case = example()
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            captured = collect(
                case,
                store,
                lambda p, f: scripted_reply(p, f, "answer"),
                harness={"id": "test", "kind": "synthetic", "version": "1"},
            )
            score(store, captured["run_id"], evaluator)
            with self.assertRaises(AlreadyClaimedError):
                score(store, captured["run_id"], evaluator)
            with self.assertRaises(AlreadyClaimedError):
                CandidateRun(case, store, harness={"id": "another"}).task()

    def test_artifact_tampering_is_detected(self):
        *_, case = example()
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            captured = collect(
                case,
                store,
                lambda p, f: scripted_reply(p, f, "answer"),
                harness={"id": "test", "kind": "synthetic", "version": "1"},
            )
            path = store.path(f"runs/{captured['run_id']}/submission.json")
            path.write_text('{"answer":"changed","files":{}}', encoding="utf-8")
            with self.assertRaises(ContractError):
                store.audit_capture(captured["run_id"])

    def test_capture_manifest_cannot_be_rewritten_without_the_ledger(self):
        *_, case = example()
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            captured = collect(
                case,
                store,
                lambda p, f: scripted_reply(p, f, "answer"),
                harness={"id": "test", "kind": "synthetic", "version": "1"},
            )
            path = store.path(f"runs/{captured['run_id']}/capture.json")
            changed = loads(path.read_bytes())
            changed["turns"] = 99
            from swe_sessionsift.contracts import canonical

            path.write_bytes(canonical(changed))
            with self.assertRaises(ContractError):
                store.audit_capture(captured["run_id"])

    def test_invalid_submission_remains_a_consumed_protocol_failure(self):
        *_, case = example()
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            with self.assertRaises(ContractError):
                collect(
                    case,
                    store,
                    lambda p, f: {"answer": "missing files"},
                    harness={"id": "broken", "kind": "synthetic", "version": "1"},
                )
            self.assertEqual(store.status()["runs"][0]["status"], "protocol_error")
            with self.assertRaises(AlreadyClaimedError):
                store.claim(case, {"id": "retry"})

    def test_evaluator_version_drift_stops_before_grade_claim(self):
        *_, evaluator, _, _, _, case = example()
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            captured = collect(
                case,
                store,
                lambda p, f: scripted_reply(p, f, "answer"),
                harness={"id": "test", "kind": "synthetic", "version": "1"},
            )
            original = evaluator.binding
            evaluator.binding = lambda: {**original(), "version": "changed"}
            with self.assertRaises(ContractError):
                score(store, captured["run_id"], evaluator)
            self.assertEqual(store.status()["grades"], [])


class AssetTests(unittest.TestCase):
    def test_reject_ambiguous_and_escaping_paths(self):
        for name in ("../outside", "a/../b", "/absolute", "a\\b", "C:bad", "CON.txt", "a."):
            with self.subTest(name=name), self.assertRaises(ContractError):
                assets.validate({name: assets.blob("x")})
        for files in (
            {"a": assets.blob(""), "a/b": assets.blob("")},
            {"Dir/a": assets.blob(""), "dir/b": assets.blob("")},
        ):
            with self.assertRaises(ContractError):
                assets.validate(files)

    def test_binary_round_trip_and_immutable_materialization(self):
        files = {"file.bin": assets.from_bytes(b"\xff\x00\x01"), "empty.txt": assets.blob("")}
        self.assertEqual(assets.unpack(assets.pack(files)), files)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "files"
            assets.materialize(files, root)
            if os.name == "nt":
                with self.assertRaises(ContractError):
                    assets.capture(root, original=files)
            else:
                self.assertEqual(assets.capture(root), files)
            with self.assertRaises(FileExistsError):
                assets.materialize(files, root)

    def test_digest_is_order_independent_but_type_sensitive(self):
        self.assertEqual(digest({"b": 2, "a": 1}), digest({"a": 1, "b": 2}))
        self.assertNotEqual(digest({"a": 1}), digest({"a": True}))


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from swe_sessionsift.contracts import AlreadyClaimedError, ContractError, InfrastructureError, clone
from swe_sessionsift.evaluators import TwoJudges
from swe_sessionsift.store import Store


def context():
    return {
        "input_id": "input-one",
        "evaluation_id": "formal:one",
        "criterion_ids": ["C"],
        "sources": {"s": {"text": "fact"}},
        "submission": {"answer": "fact", "files": {}},
    }


def correct(value):
    return {
        "input_id": value["input_id"],
        "criteria": {
            "C": {
                "decision": "satisfied",
                "reason": "Cited actual source and answer",
                "evidence": [{"source": "s", "start": 1, "end": 1, "quote": "fact"}],
                "submission": [{"source": "answer", "start": 1, "end": 1, "quote": "fact"}],
            }
        },
    }


class RoleLedgerTests(unittest.TestCase):
    def test_model_roles_require_a_real_durable_store(self):
        judges = TwoJudges({"a": correct, "b": correct}, versions={"a": "one", "b": "two"})
        with self.assertRaises(ContractError):
            judges.evaluate(context())

    def test_captured_roles_are_replayed_without_resampling(self):
        calls = []

        def actor(value):
            calls.append(value["input_id"])
            return correct(value)

        with tempfile.TemporaryDirectory() as temporary:
            judges = TwoJudges({"a": actor, "b": actor}, versions={"a": "one", "b": "two"})
            judges.store = Store(Path(temporary) / "study")
            first = judges.evaluate(context())
            second = judges.evaluate(context())
            self.assertEqual(first, second)
            self.assertEqual(len(calls), 2)
            changed = clone(context())
            changed["input_id"] = "another-answer"
            with self.assertRaises(ContractError):
                judges.evaluate(changed)
            self.assertEqual(len(calls), 2)

    def test_first_reply_survives_a_second_role_infrastructure_failure(self):
        calls = []

        def first(value):
            calls.append("a")
            return correct(value)

        def broken(value):
            calls.append("b")
            raise InfrastructureError("Synthetic second-role transport failure")

        with tempfile.TemporaryDirectory() as temporary:
            judges = TwoJudges({"a": first, "b": broken}, versions={"a": "one", "b": "two"})
            judges.store = Store(Path(temporary) / "study")
            with self.assertRaises(InfrastructureError):
                judges.evaluate(context())
            self.assertEqual(
                [row["state"] for row in judges.store.status()["roles"]], ["captured", "failed"]
            )
            with self.assertRaises(AlreadyClaimedError):
                judges.evaluate(context())
            self.assertEqual(calls, ["a", "b"])
            self.assertEqual(len(list(judges.store.root.glob("roles/*/response.json"))), 1)

    def test_invalid_captured_reply_is_not_turned_into_an_outage_or_retried(self):
        calls = []

        def invalid(value):
            calls.append("called")
            return {"unexpected": "Captured actual response"}

        with tempfile.TemporaryDirectory() as temporary:
            judges = TwoJudges({"a": invalid, "b": correct}, versions={"a": "one", "b": "two"})
            judges.store = Store(Path(temporary) / "study")
            for _ in range(2):
                with self.assertRaises(ContractError):
                    judges.evaluate(context())
            self.assertEqual(calls, ["called"])
            self.assertEqual(judges.store.status()["roles"][0]["state"], "captured")

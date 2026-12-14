import asyncio
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import case_inputs

from swe_sessionsift import assets, cli, plugins
from swe_sessionsift.contracts import (
    ContractError,
    InfrastructureError,
    canonical,
    clone,
    digest,
    seal,
)
from swe_sessionsift.evaluators import JsonFields, TwoJudges, grade
from swe_sessionsift.execution import CandidateRun, collect, score
from swe_sessionsift.qualification import calibrate, qualify
from swe_sessionsift.recovery import prepare
from swe_sessionsift.sources import normalize
from swe_sessionsift.store import Store


def case_fixture(profile="answer"):
    source, proposal, evidence, controls, evaluator = case_inputs.fixtures(profile)
    draft = prepare(normalize(source), proposal, evidence)
    certificate = calibrate(draft, controls, evaluator)
    return qualify(draft, certificate, case_inputs.synthetic_reviews(draft, certificate)), evaluator


class FrozenInputRegressions(unittest.TestCase):
    def test_mutating_callers_case_cannot_change_later_releases(self):
        case, _ = case_fixture("multi-turn")
        expected = clone(case["body"]["draft"]["body"]["releases"][1]["files"])
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            run = CandidateRun(case, store, harness={"id": "fixture", "kind": "synthetic"})
            case["body"]["draft"]["body"]["releases"][1]["files"]["step-two.txt"] = assets.blob(
                "Unreviewed replacement after qualification."
            )
            first = run.task()
            run.submit(case_inputs.scripted_reply(first, run.files, "multi-turn"))
            self.assertEqual(run.files["step-two.txt"], expected["step-two.txt"])

    def test_unexposed_run_does_not_claim_or_write_failure(self):
        case, _ = case_fixture()
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            run = CandidateRun(case, store, harness={"id": "discovery", "kind": "synthetic"})
            self.assertEqual(store.status()["runs"], [])
            run.fail("interrupted", "Discovery-only server closed")
            self.assertEqual(store.status()["runs"], [])
            self.assertFalse((store.root / "runs").exists())
            active = CandidateRun(case, store, harness={"id": "real-start", "kind": "synthetic"})
            active.task()
            self.assertEqual(len(store.status()["runs"]), 1)
            active.fail("interrupted", "Synthetic test complete")

    def test_run_loads_evaluator_before_collect(self):
        case, _ = case_fixture()
        args = SimpleNamespace(
            case=Path("unused-case.json"),
            study=Path("unused-study"),
            replay=None,
            harness="fixture",
            evaluator="missing",
            command="run",
            wsl_distro=None,
        )
        harness = plugins.Harness("fixture", "1", "synthetic", lambda public, files: {})
        with (
            patch.object(cli, "read_json", return_value=case),
            patch.object(cli, "Store") as store,
            patch.object(cli, "collect", return_value={"run_id": "not-dispatched"}) as dispatched,
            patch.object(plugins, "harness", return_value=harness),
            patch.object(plugins, "evaluator", side_effect=ContractError("Missing evaluator")),
        ):
            with self.assertRaises(ContractError):
                cli._collect(args)
            dispatched.assert_not_called()
            store.assert_not_called()

    def test_run_checks_frozen_evaluator_before_collect(self):
        case, evaluator = case_fixture()
        args = SimpleNamespace(
            case=Path("unused-case.json"),
            study=Path("unused-study"),
            replay=None,
            harness="fixture",
            evaluator="fixture",
            command="run",
            wsl_distro=None,
        )
        harness = plugins.Harness("fixture", "1", "synthetic", lambda public, files: {})
        original = evaluator.binding
        evaluator.binding = lambda: {**original(), "version": "unqualified-change"}
        with (
            patch.object(cli, "read_json", return_value=case),
            patch.object(cli, "Store"),
            patch.object(cli, "collect", return_value={"run_id": "not-dispatched"}) as dispatched,
            patch.object(plugins, "harness", return_value=harness),
            patch.object(plugins, "evaluator", return_value=evaluator),
        ):
            with self.assertRaises(ContractError):
                cli._collect(args)
            dispatched.assert_not_called()

    def test_native_readiness_failure_is_pre_dispatch(self):
        case, evaluator = case_fixture()
        args = SimpleNamespace(
            case=Path("unused"),
            study=Path("unused"),
            replay=None,
            harness="fixture",
            evaluator="fixture",
            command="run",
            wsl_distro=None,
        )
        with (
            patch.object(cli, "read_json", return_value=case),
            patch.object(cli, "Store") as store,
            patch.object(cli, "collect") as dispatched,
            patch.object(plugins, "evaluator", return_value=evaluator),
            patch.object(
                evaluator, "preflight", side_effect=InfrastructureError("missing runtime")
            ),
        ):
            with self.assertRaises(InfrastructureError):
                cli._collect(args)
            dispatched.assert_not_called()
            store.assert_not_called()


class ScoreAuditRegressions(unittest.TestCase):
    def _scored(self, directory):
        case, evaluator = case_fixture()
        store = Store(directory)
        captured = collect(
            case,
            store,
            lambda public, files: {"answer": '{"flag":"wrong"}', "files": files},
            harness={"id": "incorrect-fixture", "kind": "synthetic"},
        )
        result = score(store, captured["run_id"], evaluator)
        self.assertEqual(result["outcome"], "UNSOLVED")
        return store, captured["run_id"], result

    def test_audit_verifies_final_score_not_just_capture(self):
        with tempfile.TemporaryDirectory() as temporary:
            store, run_id, _ = self._scored(Path(temporary) / "study")
            result = store.audit(run_id)
            self.assertEqual(result["status"], "score_verified")
            self.assertEqual(result["outcome"], "UNSOLVED")
            self.assertEqual(result["new_model_calls"], 0)

    def test_wrong_or_missing_score_is_rejected(self):
        for mutation in ("outcome", "case_id", "run_id", "capture_id", "assurance", "missing"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as temporary:
                store, run_id, result = self._scored(Path(temporary) / "study")
                path = store.path(f"runs/{run_id}/score.json")
                if mutation == "missing":
                    path.unlink()
                else:
                    result[mutation] = "changed"
                    path.write_bytes(canonical(result))
                with self.assertRaises((ContractError, OSError)):
                    store.audit(run_id)

    def test_semantic_binding_is_checked_even_when_transport_digest_matches(self):
        for mutation in ("outcome", "evaluation_id", "observations"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as temporary:
                store, run_id, receipt = self._scored(Path(temporary) / "study")
                if mutation == "outcome":
                    receipt["outcome"] = "SOLVED"
                else:
                    body = receipt["grade"]["body"]
                    body[mutation] = (
                        "run:another" if mutation == "evaluation_id" else [{"not": "captured"}]
                    )
                    receipt["grade"] = seal(receipt["grade"]["schema"], body)
                store.path(f"runs/{run_id}/score.json").write_bytes(canonical(receipt))
                with store.database() as db:
                    db.execute(
                        "UPDATE score_bindings SET score_id=? WHERE run_id=?",
                        (digest(receipt), run_id),
                    )
                with self.assertRaises(ContractError):
                    store.audit(run_id)

    def test_legacy_score_is_not_backfilled_as_verified(self):
        with tempfile.TemporaryDirectory() as temporary:
            store, run_id, _ = self._scored(Path(temporary) / "study")
            with store.database() as db:
                db.execute("DELETE FROM score_bindings WHERE run_id=?", (run_id,))
            with self.assertRaisesRegex(ContractError, "no original binding"):
                Store(store.root, create=False).audit(run_id)
            with store.database(readonly=True) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM score_bindings").fetchone()[0], 0)

    def test_cold_audit_replays_original_judge_records_without_calls(self):
        calls = []

        def judge(context):
            calls.append(context["evaluation_id"])
            judged = JsonFields().evaluate(context)["criteria"]
            rows = {}
            for key, row in judged.items():
                claim = context["claims"][0]
                answer = context["submission"]["answer"]
                field = context["config"]["checks"][key]["field"]
                omitted = field not in answer
                rows[key] = {
                    **row,
                    "evidence": claim["citations"],
                    **({"omitted_claim": claim["id"]} if omitted else {}),
                    "submission": [
                        {
                            "source": "answer",
                            "start": 1,
                            "end": len(context["submission"]["answer"].splitlines()),
                            "quote": context["submission"]["answer"].strip(),
                        }
                    ]
                    if not omitted
                    else [],
                }
            return {"input_id": context["input_id"], "criteria": rows}

        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            source, proposal, evidence, controls, _ = case_inputs.fixtures()
            evaluator = TwoJudges(
                {"a": judge, "b": judge}, versions={"a": "fixture-a", "b": "fixture-b"}
            )
            evaluator.store = store
            proposal["evaluator"]["id"] = evaluator.evaluator_id
            draft = prepare(normalize(source), proposal, evidence)
            calibrated = calibrate(draft, controls, evaluator)
            case = qualify(draft, calibrated, case_inputs.synthetic_reviews(draft, calibrated))
            captured = collect(
                case,
                store,
                lambda public, files: case_inputs.scripted_reply(public, files, "answer"),
                harness={"id": "synthetic", "kind": "synthetic"},
            )
            score(store, captured["run_id"], evaluator)
            before = len(calls)
            self.assertEqual(store.audit(captured["run_id"])["status"], "score_verified")
            self.assertEqual(len(calls), before)
            self.assertEqual(len(set(calls[-4:])), 2)
            key = digest(["run:" + captured["run_id"] + ":claim:" + digest(["C1", "G1"]), "a"])
            path = store.path(f"roles/{key}/response.json")
            path.write_bytes(canonical({"response": {}, "captured_at": "changed"}))
            with self.assertRaises(ContractError):
                store.audit(captured["run_id"])


class PortablePathRegressions(unittest.TestCase):
    def test_actual_filenames_reject_windows_metacharacters(self):
        for name in ("bad?.txt", "bad*.txt", "bad|name.txt", "bad<.txt", "bad>.txt", 'bad".txt'):
            with self.subTest(name=name), self.assertRaises(ContractError):
                assets.validate({name: assets.blob("data")})

    def test_delivery_globs_remain_valid(self):
        source, proposal, evidence, _, _ = case_inputs.fixtures("files")
        proposal["delivery"]["allowed_paths"] = ["**/*.txt", "status.?xt"]
        self.assertEqual(
            prepare(normalize(source), proposal, evidence)["body"]["delivery"]["allowed_paths"],
            ["**/*.txt", "status.?xt"],
        )


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Install the optional MCP extra")
class MCPDiscoveryRegressions(unittest.TestCase):
    def test_server_construction_does_not_claim_a_case(self):
        from swe_sessionsift.mcp_server import candidate_server

        case, _ = case_fixture()
        with tempfile.TemporaryDirectory() as temporary:
            store = Store(Path(temporary) / "study")
            _, run = candidate_server(case, store)
            self.assertFalse(run.exposed)
            self.assertEqual(store.status()["runs"], [])


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Install the optional MCP extra")
class MCPActivationIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_discovery_restart_preserves_first_activation_and_budget(self):
        import sys

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        case, _ = case_fixture()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case_file = root / "case.json"
            case_file.write_bytes(canonical(case))
            store = Store(root / "study")
            parameters = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-B",
                    "-m",
                    "swe_sessionsift.mcp_server",
                    "--role",
                    "candidate",
                    "--case",
                    str(case_file),
                    "--study",
                    str(store.root),
                    "--max-seconds",
                    "2",
                ],
            )
            async with stdio_client(parameters) as streams:
                async with ClientSession(*streams) as client:
                    await client.initialize()
                    await client.list_tools()
            self.assertEqual(store.status()["runs"], [])
            async with stdio_client(parameters) as streams:
                async with ClientSession(*streams) as client:
                    await client.initialize()
                    await asyncio.sleep(2.2)
                    response = await client.call_tool("get_task", {})
                    self.assertFalse(response.is_error, response.content)
                    self.assertEqual(len(store.status()["runs"]), 1)
            self.assertEqual(store.status()["runs"][0]["status"], "interrupted")


@unittest.skipUnless(os.environ.get("SESSIONSIFT_TEST_IMAGE"), "Actual Docker tests are opt-in")
class NativeOracleRegressions(unittest.TestCase):
    def test_early_exit_is_not_a_successful_implementation(self):
        source, proposal, evidence, controls, evaluator = case_inputs.fixtures(
            "native",
            image=os.environ["SESSIONSIFT_TEST_IMAGE"],
            wsl_distro=os.environ.get("SESSIONSIFT_TEST_WSL"),
        )
        draft = prepare(normalize(source), proposal, evidence)
        for code in ("raise SystemExit(0)\n", "import os\nos._exit(0)\n"):
            with self.subTest(code=code):
                answer = clone(controls["positive"]["submission"])
                answer["files"]["hello.py"] = assets.blob(code)
                result = grade(draft, answer, evaluator, "synthetic:early-exit")
                if result["body"]["outcome"] == "INFRA_ERROR":
                    raise InfrastructureError(str(result["body"]["details"]))
                self.assertEqual(result["body"]["outcome"], "UNSOLVED")

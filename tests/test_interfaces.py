import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import case_inputs

from swe_sessionsift import __version__
from swe_sessionsift.assets import blob
from swe_sessionsift.cli import install_skill
from swe_sessionsift.contracts import ContractError, canonical
from swe_sessionsift.evaluators import FileAssertions
from swe_sessionsift.execution import score
from swe_sessionsift.qualification import calibrate, qualify
from swe_sessionsift.recovery import prepare
from swe_sessionsift.sources import normalize
from swe_sessionsift.store import Store


def case_fixture(profile="files"):
    source, proposal, evidence, controls, evaluator = case_inputs.fixtures(profile)
    draft = prepare(normalize(source), proposal, evidence)
    certificate = calibrate(draft, controls, evaluator)
    return qualify(draft, certificate, case_inputs.synthetic_reviews(draft, certificate))


def command(*arguments, data=None):
    return subprocess.run(
        [sys.executable, "-B", "-m", "swe_sessionsift", *arguments],
        input=json.dumps(data).encode() if data is not None else None,
        capture_output=True,
        timeout=60,
    )


class CLITests(unittest.TestCase):
    def test_recover_hold_is_machine_readable(self):
        source, proposal, *_ = case_inputs.fixtures()
        result = command(
            "recover",
            data={
                "source": source,
                "author": proposal["author"],
                "clearance": proposal["clearance"],
            },
        )
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout)["tasks"][0]["status"], "hold")

    def test_version_and_doctor(self):
        self.assertEqual(command("--version").stdout.strip(), __version__.encode("ascii"))
        result = command("doctor")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(json.loads(result.stdout)["models_configured_by_core"])

    def test_json_contract_failure_has_no_success_stdout(self):
        result = command("normalize", data={})
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertIn(b"source", result.stderr)

    def test_contract_contains_field_guidance_without_case_data(self):
        contract = json.loads(command("contract").stdout)
        _, proposal, *_ = case_inputs.fixtures()
        self.assertEqual(set(contract["proposal"]), set(proposal))
        self.assertEqual(contract["source"]["kind"], "user_provided")
        self.assertNotIn("session", contract)
        self.assertNotIn("reviews", contract)

    def test_normalize_to_anchors_and_fresh_output_guard(self):
        source, *_ = case_inputs.fixtures("multi-turn")
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "session.json"
            first = command("normalize", "--output", path, data={"source": source})
            self.assertEqual(first.returncode, 0, first.stderr)
            session = json.loads(path.read_bytes())
            direct = command("anchors", "--input", path)
            wrapped = command("anchors", data={"session": session})
            self.assertEqual(direct.returncode, 0, direct.stderr)
            self.assertEqual(direct.stdout, wrapped.stdout)
            self.assertEqual(len(json.loads(direct.stdout)), 2)
            second = command("normalize", "--output", path, data={"source": source})
            self.assertEqual(second.returncode, 2)
            self.assertEqual(json.loads(path.read_bytes()), session)

    def test_cli_run_and_audit_a_captured_replay(self):
        case = case_fixture()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            frozen = root / "case.json"
            frozen.write_bytes(canonical(case))
            replies = root / "responses.json"
            _, _, _, controls, _ = case_inputs.fixtures("files")
            reply = controls["positive"]["submission"]
            replies.write_bytes(canonical({"responses": [reply]}))
            study = root / "study"
            result = command(
                "run",
                "--case",
                frozen,
                "--study",
                study,
                "--replay",
                replies,
                "--evaluator",
                "builtin/files-v1",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            value = json.loads(result.stdout)
            self.assertEqual(value["outcome"], "SOLVED")
            audited = command("audit", "--study", study, "--run-id", value["run_id"])
            self.assertEqual(audited.returncode, 0, audited.stderr)

    def test_calibration_failure_returns_nonzero_with_retained_record(self):
        source, proposal, evidence, controls, _ = case_inputs.fixtures()
        controls["wrong"]["submission"]["answer"] = '{"flag":"--quiet","exit_code":0} '
        draft = prepare(normalize(source), proposal, evidence)
        result = command(
            "calibrate",
            "--evaluator",
            "builtin/json-fields-v1",
            data={"draft": draft, "controls": controls},
        )
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(json.loads(result.stdout)["body"]["status"], "rejected")

    def test_privacy_findings_do_not_echo_values(self):
        result = command("privacy-scan", data={"text": "/home/fictional-person/private.txt"})
        self.assertEqual(result.returncode, 3)
        self.assertNotIn(b"fictional-person", result.stdout)
        self.assertFalse(json.loads(result.stdout)["privacy_clearance_claimed"])

    @unittest.skipIf(os.name == "nt", "Symlinks may require Windows privileges")
    def test_skill_does_not_follow_linked_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / "link").symlink_to(root, target_is_directory=True)
            with self.assertRaisesRegex(ContractError, "traverses a link"):
                install_skill(root / "link" / "skills")
            self.assertFalse((root / "skills").exists())

    def test_skill_install_is_complete_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary).resolve() / "skills"
            value = install_skill(output)
            self.assertEqual(value["status"], "installed")
            skill = output / "swe-sessionsift" / "SKILL.md"
            self.assertTrue(skill.read_text().startswith("---\nname: swe-sessionsift\n"))
            self.assertTrue((skill.parent / "references" / "contract.md").is_file())
            with self.assertRaises(ContractError):
                install_skill(output)


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Install the optional MCP extra")
class MCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_curator_uses_the_real_stdio_protocol(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=sys.executable, args=["-B", "-m", "swe_sessionsift.mcp_server"]
        )
        async with stdio_client(params) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                tools = await session.list_tools()
                names = {item.name for item in tools.tools}
                self.assertEqual(
                    names,
                    {
                        "describe_contract",
                        "normalize_session",
                        "suggest_task_anchors",
                        "recover_tasks",
                        "prepare_task",
                        "inspect_review_packet",
                    },
                )
                description = await session.call_tool("describe_contract", {})
                self.assertFalse(description.is_error)
                self.assertEqual(
                    json.loads(description.content[0].text), json.loads(command("contract").stdout)
                )
                source, *_ = case_inputs.fixtures()
                response = await session.call_tool("normalize_session", {"source": source})
                self.assertFalse(response.is_error)
                content = json.loads(response.content[0].text)
                self.assertEqual(content["schema"], "sessionsift/session/v1")
                source, proposal, _, _, _ = case_inputs.fixtures("files")
                data = {
                    "source": source,
                    "author": proposal["author"],
                    "clearance": proposal["clearance"],
                    "inputs": {"u1": proposal["releases"][0]["files"]},
                }
                drafts = await session.call_tool("recover_tasks", {"data": data})
                self.assertFalse(drafts.is_error)
                self.assertEqual(
                    json.loads(drafts.content[0].text),
                    json.loads(command("recover", data=data).stdout),
                )
                failed = await session.call_tool(
                    "prepare_task",
                    {
                        "session": content,
                        "proposal": {},
                        "evidence": [],
                    },
                )
                self.assertTrue(failed.is_error)

    async def test_candidate_tools_capture_files_without_exposing_private_data(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        case = case_fixture()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case_file = root / "case.json"
            case_file.write_bytes(canonical(case))
            study = root / "study"
            params = StdioServerParameters(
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
                    str(study),
                ],
            )
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    tools = {item.name for item in (await session.list_tools()).tools}
                    self.assertEqual(
                        tools, {"get_task", "read_file", "write_file", "delete_file", "submit"}
                    )
                    first = await session.call_tool("get_task", {})
                    packet = json.loads(first.content[0].text)
                    self.assertNotIn("criteria", packet)
                    self.assertNotIn("calibration", packet)
                    hidden = await session.call_tool("read_file", {"path": "../case.json"})
                    self.assertTrue(hidden.is_error)
                    protected = await session.call_tool(
                        "write_file", {"path": "README.md", "content": "bad"}
                    )
                    self.assertTrue(protected.is_error)
                    write = await session.call_tool(
                        "write_file", {"path": "status.txt", "content": "Ready\n"}
                    )
                    self.assertFalse(write.is_error)
                    submitted = await session.call_tool(
                        "submit", {"answer": "Updated the requested status."}
                    )
                    self.assertFalse(submitted.is_error)
                    result = json.loads(submitted.content[0].text)
                    self.assertEqual(result["status"], "captured")
                    repeated = await session.call_tool("submit", {"answer": "again"})
                    self.assertTrue(repeated.is_error)
            store = Store(study)
            self.assertEqual(store.audit_capture(result["run_id"])["status"], "capture_verified")
            self.assertEqual(score(store, result["run_id"], FileAssertions())["outcome"], "SOLVED")

    async def test_native_command_goes_through_the_actual_mcp_tool(self):
        image = os.environ.get("SESSIONSIFT_TEST_IMAGE")
        if not image:
            self.skipTest("Set SESSIONSIFT_TEST_IMAGE for actual native MCP execution")
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case_file = root / "case.json"
            case_file.write_bytes(canonical(case_fixture()))
            args = [
                "-B",
                "-m",
                "swe_sessionsift.mcp_server",
                "--role",
                "candidate",
                "--case",
                str(case_file),
                "--study",
                str(root / "study"),
                "--image",
                image,
            ]
            if os.environ.get("SESSIONSIFT_TEST_WSL"):
                args.extend(["--wsl-distro", os.environ["SESSIONSIFT_TEST_WSL"]])
            async with stdio_client(
                StdioServerParameters(command=sys.executable, args=args)
            ) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    response = await session.call_tool(
                        "run_command",
                        {
                            "argv": [
                                "python3",
                                "-c",
                                "import os; from pathlib import Path; "
                                "assert os.geteuid() != 0; assert not Path('/evaluator').exists(); "
                                "Path('status.txt').write_text('Ready\\n'); print('native-ok')",
                            ]
                        },
                    )
                    self.assertFalse(response.is_error, response.content)
                    value = json.loads(response.content[0].text)
                    self.assertEqual(value["exit_code"], 0, value)
                    self.assertIn("native-ok", value["stdout"])
                    captured = await session.call_tool(
                        "submit", {"answer": "Native edit captured."}
                    )
                    result = json.loads(captured.content[0].text)
            store = Store(root / "study")
            final = store.read(f"runs/{result['run_id']}/submission.json")
            self.assertEqual(final["files"]["status.txt"], blob("Ready\n"))
            self.assertEqual(score(store, result["run_id"], FileAssertions())["outcome"], "SOLVED")

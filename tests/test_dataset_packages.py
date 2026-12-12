import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from swe_sessionsift import assets
from swe_sessionsift.contracts import ContractError, InfrastructureError, byte_digest
from swe_sessionsift.dataset_packages import Package, main
from swe_sessionsift.evaluators import NativeCommands


class DatasetPackageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "package"
        self.root.mkdir()
        contents = {
            "public/task.txt": ("instruction", b"Implement a standalone example function."),
            "reference/example.py": ("reference", b"def example():\n    return 42\n"),
            "evaluator/check.py": ("evaluator", b"# Synthetic fixture, never executed.\n"),
            "ATTRIBUTION.txt": ("metadata", b"Synthetic fixture; MIT.\n"),
        }
        for name, (_, raw) in contents.items():
            path = self.root.joinpath(*name.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.manifest = {
            "schema": "sessionsift.dataset-package/v3",
            "id": "task-" + "1" * 20,
            "title": "Synthetic fixture",
            "framework": NativeCommands().binding(),
            "source": {
                "dataset": "Synthetic unit-test fixture",
                "origin": "upstream_simulated_user_not_human",
                "license": "MIT",
                "url": "https://example.invalid/synthetic-fixture",
                "revision": "synthetic",
                "changes": "No real source or claimed execution.",
            },
            "runtime": {
                "image": "example.invalid/runtime@sha256:" + "0" * 64,
                "platform": "linux/amd64",
                "command": ["python", "/evaluator/check.py"],
                "timeout": 10,
            },
            "checks": [
                {
                    "id": "behavior",
                    "quote": "standalone example function",
                    "description": "Synthetic behavioral fixture.",
                }
            ],
            "files": {
                name: {"role": role, "bytes": len(raw), "sha256": byte_digest(raw)}
                for name, (role, raw) in contents.items()
            },
            "controls": [
                {"id": "reference", "kind": "reference", "expected": "SOLVED"},
                {
                    "id": "equivalent",
                    "kind": "whitespace",
                    "file": "example.py",
                    "expected": "SOLVED",
                },
                {"id": "no-op", "kind": "empty", "expected": "UNSOLVED"},
                {
                    "id": "wrong",
                    "kind": "replace",
                    "file": "example.py",
                    "before": "return 42",
                    "after": "return 0",
                    "target": "behavior",
                    "expected": "UNSOLVED",
                },
            ],
        }
        self.save()

    def tearDown(self):
        self.temporary.cleanup()

    def save(self):
        (self.root / "package.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    @staticmethod
    def result(*, passed=True, exit_passed=None, checks=None):
        if exit_passed is None:
            exit_passed = passed
        return {
            "criteria": {
                "package": {
                    "decision": "satisfied" if exit_passed else "violated",
                    "reason": "Synthetic native result.",
                }
            },
            "details": {
                "native_observations": {
                    "package": {
                        "stdout": json.dumps(
                            {
                                "schema": "sessionsift.native-checks/v1",
                                "checks": checks
                                if checks is not None
                                else [
                                    {
                                        "id": "behavior",
                                        "passed": passed,
                                        "reason": "Synthetic check.",
                                    }
                                ],
                            }
                        ),
                    }
                }
            },
        }

    def test_exact_inventory_and_instruction(self):
        package = Package(self.root)
        self.assertEqual(len(package.files), 5)
        self.assertIn("standalone example", package.instruction)
        self.assertEqual(set(package.role_files("reference")), {"example.py"})

    def test_prepare_never_copies_hidden_material(self):
        package = Package(self.root)
        destination = Path(self.temporary.name) / "workspace"
        receipt = package.prepare(destination)
        self.assertEqual(list(destination.iterdir()), [])
        self.assertFalse(receipt["references_or_evaluators_supplied"])
        self.assertNotIn("return 42", json.dumps(receipt))

    def test_prepare_cannot_modify_package(self):
        with self.assertRaises(ContractError):
            Package(self.root).prepare(self.root / "workspace")

    def test_changed_file_rejected(self):
        (self.root / "reference" / "example.py").write_text("changed", encoding="utf-8")
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_extra_file_rejected(self):
        (self.root / "unlisted.txt").write_text("extra", encoding="utf-8")
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_role_cannot_expose_reference_as_input(self):
        self.manifest["files"]["reference/example.py"]["role"] = "input"
        self.save()
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_duplicate_check_rejected(self):
        self.manifest["checks"].append(dict(self.manifest["checks"][0]))
        self.save()
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_uncited_check_rejected(self):
        self.manifest["checks"][0]["quote"] = "Not in the request"
        self.save()
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_unpinned_runtime_rejected(self):
        self.manifest["runtime"]["image"] = "example:latest"
        self.save()
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_changed_framework_rejected(self):
        self.manifest["framework"]["framework_sha256"] = "0" * 64
        self.save()
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_control_roles_cannot_change_expected_outcome(self):
        self.manifest["controls"][0]["expected"] = "UNSOLVED"
        self.save()
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_mutation_requires_one_actual_source_occurrence(self):
        package = Package(self.root)
        control = dict(self.manifest["controls"][-1], before="not present")
        with self.assertRaises(ContractError):
            package.control_files(control)

    def test_distinct_equivalent_is_a_positive_control(self):
        control = {
            "id": "alternative",
            "kind": "equivalent",
            "file": "example.py",
            "before": "return 42",
            "after": "return 6 * 7",
            "expected": "SOLVED",
        }
        self.manifest["controls"].append(control)
        self.save()
        package = Package(self.root)
        self.assertIn(
            b"return 6 * 7", assets.bytes_of(package.control_files(control)["example.py"])
        )

    def test_unused_control_fields_rejected(self):
        self.manifest["controls"][0]["file"] = "example.py"
        self.save()
        with self.assertRaises(ContractError):
            Package(self.root)

    def test_whitespace_equivalent_preserves_the_hashbang_position(self):
        path = self.root / "reference" / "example.py"
        raw = b"#!/usr/bin/env node\r\nmodule.exports = 42;\r\n"
        path.write_bytes(raw)
        self.manifest["files"]["reference/example.py"].update(
            bytes=len(raw), sha256=byte_digest(raw)
        )
        self.save()
        package = Package(self.root)
        result = package.control_files(self.manifest["controls"][1])
        self.assertEqual(
            assets.bytes_of(result["example.py"]),
            b"#!/usr/bin/env node\r\n\nmodule.exports = 42;\r\n",
        )

    def test_shared_evaluator_and_aggregate_are_used(self):
        package = Package(self.root)
        submitted = {"example.py": assets.blob("def example():\n    return 43\n")}
        with patch(
            "swe_sessionsift.dataset_packages.NativeCommands.evaluate",
            return_value=self.result(),
        ) as evaluate:
            result = package.evaluate(submitted)
        self.assertEqual(result["outcome"], "SOLVED")
        context = evaluate.call_args.args[0]
        self.assertEqual(context["submission"]["files"], submitted)
        self.assertEqual(set(context["config"]["evaluator_files"]), {"check.py"})
        self.assertNotIn("return 42", json.dumps(context))

    def test_bare_success_or_missing_checks_is_not_pass(self):
        package = Package(self.root)
        with patch(
            "swe_sessionsift.dataset_packages.NativeCommands.evaluate",
            return_value=self.result(checks=[]),
        ):
            with self.assertRaises(ContractError):
                package.evaluate({})

    def test_native_exit_must_match_substantive_decisions(self):
        package = Package(self.root)
        with patch(
            "swe_sessionsift.dataset_packages.NativeCommands.evaluate",
            return_value=self.result(passed=False, exit_passed=True),
        ):
            with self.assertRaises(ContractError):
                package.evaluate({})

    def test_infrastructure_failure_is_not_unsolved(self):
        package = Package(self.root)
        with patch(
            "swe_sessionsift.dataset_packages.NativeCommands.evaluate",
            side_effect=InfrastructureError("synthetic missing runtime"),
        ):
            self.assertEqual(package.evaluate({})["outcome"], "INFRA_ERROR")

    def test_self_test_stops_and_cli_returns_failure(self):
        package = Package(self.root)
        with patch.object(package, "evaluate", return_value={"outcome": "UNSOLVED"}) as evaluate:
            result = package.self_test()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(evaluate.call_count, 1)
        with (
            patch.object(Package, "self_test", return_value=result),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(main(["self-test", str(self.root)]), 3)


if __name__ == "__main__":
    unittest.main()

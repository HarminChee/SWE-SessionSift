import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path

from swe_sessionsift import assets
from swe_sessionsift.contracts import ContractError
from swe_sessionsift.evaluators import FileAssertions
from swe_sessionsift.runtime import Docker


class NativeArchiveTests(unittest.TestCase):
    def test_round_trip_preserves_changed_modes_and_primary_bytes(self):
        files = {
            "plain.txt": assets.blob("a\r\nb\n"),
            "bin/data": assets.from_bytes(b"\xff\x00"),
            "bin/run": assets.blob("#!/bin/sh\nexit 0\n", executable=True),
        }
        self.assertEqual(assets.unpack(assets.pack(files)), files)

    def test_carrier_rejects_links_traversal_and_duplicate_files(self):
        for name, kind in (
            ("../outside", tarfile.REGTYPE),
            ("link", tarfile.SYMTYPE),
            ("link", tarfile.LNKTYPE),
            ("pipe", tarfile.FIFOTYPE),
        ):
            with self.subTest(name=name, kind=kind):
                buffer = io.BytesIO()
                with tarfile.open(fileobj=buffer, mode="w") as archive:
                    info = tarfile.TarInfo(name)
                    info.type = kind
                    info.linkname = "/outside"
                    archive.addfile(info, io.BytesIO())
                with self.assertRaises(ContractError):
                    assets.unpack(buffer.getvalue())
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for _ in range(2):
                archive.addfile(tarfile.TarInfo("duplicate"), io.BytesIO())
        with self.assertRaises(ContractError):
            assets.unpack(buffer.getvalue())

    def test_executable_assertions_use_observed_snapshot_metadata(self):
        evaluator = FileAssertions()
        context = {
            "criterion_ids": ["C"],
            "config": {
                "checks": {
                    "C": {"path": "tool", "operation": "executable", "value": True},
                }
            },
            "submission": {"answer": "", "files": {"tool": assets.blob("exit 0")}},
        }
        self.assertEqual(evaluator.evaluate(context)["criteria"]["C"]["decision"], "violated")
        context["submission"]["files"]["tool"]["executable"] = True
        self.assertEqual(evaluator.evaluate(context)["criteria"]["C"]["decision"], "satisfied")

    @unittest.skipUnless(os.name == "nt", "Windows-specific metadata gate")
    def test_original_flags_are_not_a_windows_mode_observation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "files"
            files = {"script": assets.blob("exit 0", executable=True)}
            assets.materialize(files, root)
            with self.assertRaisesRegex(ContractError, "POSIX executable"):
                assets.capture(root, original=files)


@unittest.skipUnless(os.environ.get("SESSIONSIFT_TEST_IMAGE"), "Actual Docker tests are opt-in")
class NativeModeIntegration(unittest.TestCase):
    def test_native_mode_changes_and_new_executables_are_captured(self):
        runtime = Docker(
            os.environ["SESSIONSIFT_TEST_IMAGE"], wsl_distro=os.environ.get("SESSIONSIFT_TEST_WSL")
        )
        program = (
            "from pathlib import Path; "
            "Path('old.sh').chmod(0o755); "
            "p=Path('new.sh'); p.write_text('exit 0\\n'); p.chmod(0o755)"
        )
        result, files = runtime.run_snapshot(
            ["python3", "-c", program], {"old.sh": assets.blob("exit 0\n")}
        )
        self.assertEqual(result["exit_code"], 0, result["stderr"])
        self.assertEqual(files["old.sh"], assets.blob("exit 0\n", executable=True))
        self.assertEqual(files["new.sh"], assets.blob("exit 0\n", executable=True))
        recorded = {row["path"]: row for row in result["workspace_snapshot"]["output_files"]}
        self.assertTrue(recorded["old.sh"]["executable"])
        self.assertTrue(recorded["new.sh"]["executable"])
        self.assertNotEqual(runtime._call(["inspect", result["container_id"]]).returncode, 0)
        volume = result["isolation_witness"]["native_volumes"]["/workspace"]
        self.assertNotEqual(runtime._call(["volume", "inspect", volume]).returncode, 0)

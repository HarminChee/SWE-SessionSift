import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import case_inputs

from swe_sessionsift import assets
from swe_sessionsift.contracts import ContractError, InfrastructureError
from swe_sessionsift.execution import collect, score
from swe_sessionsift.qualification import calibrate, qualify
from swe_sessionsift.recovery import prepare
from swe_sessionsift.runtime import Docker
from swe_sessionsift.sources import normalize, snapshot_git
from swe_sessionsift.store import Store


class RuntimeTests(unittest.TestCase):
    def test_tagged_image_cannot_silently_pull_or_drift(self):
        with self.assertRaises(ContractError):
            Docker("python:latest")

    def test_effective_runtime_configuration_is_verified(self):
        runtime = Docker("sha256:" + "a" * 64)
        observed = []
        owner = None
        container = "b" * 64

        def run(argv, **kwargs):
            nonlocal owner
            self.assertNotIn("shell", kwargs)
            action = argv[1]
            observed.append(argv)
            if action == "image":
                stdout = json.dumps([{"Id": runtime.image}]).encode()
            elif action == "create":
                owner = argv[argv.index("--label") + 1].split("=", 1)[1]
                stdout = (container + "\n").encode()
                self.assertIn("--pull=never", argv)
                self.assertEqual(argv[argv.index("--entrypoint") + 1], "python3")
            elif action == "inspect":
                stdout = json.dumps(
                    [
                        {
                            "Id": container,
                            "Image": runtime.image,
                            "Config": {
                                "User": "65534:65534",
                                "Labels": {"sessionsift.owner": owner},
                            },
                            "HostConfig": {
                                "NetworkMode": "none",
                                "ReadonlyRootfs": True,
                                "Privileged": False,
                                "PidsLimit": 128,
                                "Memory": 512 * 1024**2,
                                "MemorySwap": 512 * 1024**2,
                                "NanoCpus": 1_000_000_000,
                                "CapDrop": ["ALL"],
                                "SecurityOpt": ["no-new-privileges"],
                                "Tmpfs": {"/tmp": "rw,nosuid,nodev,size=128m"},
                            },
                            "Mounts": [{"Destination": "/workspace", "RW": True, "Type": "bind"}],
                            "State": {
                                "OOMKilled": False,
                                "Error": "",
                                "Running": False,
                                "ExitCode": 0,
                            },
                        }
                    ]
                ).encode()
            else:
                stdout = b"observed\n" if action == "start" else b""
            return subprocess.CompletedProcess(argv, 0, stdout, b"")

        attached = subprocess.CompletedProcess(["docker"], 0, b"observed\n", b"")
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch("subprocess.run", side_effect=run),
            patch.object(Docker, "_attached", return_value=attached),
        ):
            result = runtime.run(["python3", "-c", "print('observed')"], Path(temporary))
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["stdout"], "observed\n")
        self.assertEqual(observed[-1][1:3], ["rm", "--force"])

    def test_no_host_fallback_when_docker_is_missing(self):
        runtime = Docker("sha256:" + "a" * 64)
        with patch("subprocess.run", side_effect=FileNotFoundError("missing Docker")):
            with self.assertRaises(InfrastructureError):
                runtime.available()

    def test_native_output_limit_retains_a_bounded_prefix_and_fails_explicitly(self):
        runtime = Docker("sha256:" + "a" * 64)
        prefix = [sys.executable, "-c", "import sys; sys.stdout.write('x' * 4096)"]
        with (
            patch.object(Docker, "_prefix", return_value=prefix),
            patch.object(Docker, "_owned", return_value={}),
            patch.object(Docker, "_checked", return_value=b""),
            patch("swe_sessionsift.runtime.CAPTURE_LIMIT", 1024),
        ):
            with self.assertRaises(InfrastructureError) as caught:
                runtime._attached("b" * 64, "c" * 32)
        evidence = caught.exception.evidence
        self.assertTrue(evidence["output_limit_exceeded"])
        self.assertFalse(evidence["capture_complete"])
        import base64

        self.assertEqual(len(base64.b64decode(evidence["stdout_base64"])), 1024)

    def test_cleanup_cannot_replace_the_original_failure(self):
        runtime = Docker("sha256:" + "a" * 64)
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(Docker, "available", return_value={"image_id": runtime.image}),
            patch.object(Docker, "_checked", return_value=("b" * 64).encode()),
            patch.object(
                Docker, "_owned", side_effect=[{}, InfrastructureError("cleanup failure")]
            ),
            patch.object(Docker, "_inspect", return_value={}),
            patch.object(Docker, "_attached", side_effect=InfrastructureError("original failure")),
        ):
            with self.assertRaises(InfrastructureError) as caught:
                runtime.run(["python3", "-c", "pass"], Path(temporary))
        self.assertEqual(str(caught.exception), "original failure")
        self.assertEqual(caught.exception.evidence["cleanup_error"], "cleanup failure")


class GitSnapshotTests(unittest.TestCase):
    def test_full_exact_git_bytes_without_checkout_or_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            git_dir = Path(temporary) / "fixture.git"
            subprocess.run(["git", "init", "--bare", str(git_dir)], check=True, capture_output=True)
            environment = {
                **os.environ,
                "GIT_AUTHOR_NAME": "Synthetic Fixture",
                "GIT_COMMITTER_NAME": "Synthetic Fixture",
                "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            }

            def git(*args, data=None):
                return subprocess.run(
                    ["git", "--git-dir", str(git_dir), *args],
                    input=data,
                    capture_output=True,
                    check=True,
                    env=environment,
                ).stdout.strip()

            content = b"print('not executed')\r\n"
            oid = git("hash-object", "-w", "--stdin", data=content)
            tree = git("mktree", data=b"100755 blob " + oid + b"\ttool.py\n")
            commit = git("commit-tree", tree.decode(), data=b"Synthetic source fixture\n").decode()
            snapshot = snapshot_git(git_dir, commit)
            self.assertEqual(assets.bytes_of(snapshot["body"]["files"]["tool.py"]), content)
            self.assertTrue(snapshot["body"]["files"]["tool.py"]["executable"])
            with self.assertRaises(ContractError):
                snapshot_git(git_dir, commit + "^")
            link = git("hash-object", "-w", "--stdin", data=b"../outside")
            linked_tree = git("mktree", data=b"120000 blob " + link + b"\tlink\n")
            linked_commit = git(
                "commit-tree", linked_tree.decode(), data=b"Synthetic rejected link\n"
            ).decode()
            with self.assertRaises(ContractError):
                snapshot_git(git_dir, linked_commit)


@unittest.skipUnless(os.environ.get("SESSIONSIFT_TEST_IMAGE"), "Actual Docker tests are opt-in")
class NativeIntegrationTests(unittest.TestCase):
    def test_real_nonroot_write_and_hidden_read_boundary(self):
        runtime = Docker(
            os.environ["SESSIONSIFT_TEST_IMAGE"], wsl_distro=os.environ.get("SESSIONSIFT_TEST_WSL")
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets.materialize(
                {"public.txt": assets.blob("public\n")}, root / "workspace", writable=True
            )
            private = root / "private.txt"
            private.write_text("synthetic-hidden-nonce", encoding="utf-8")
            host_path = runtime._native_path(private)
            result = runtime.run(
                [
                    "python3",
                    "-c",
                    "import os,sys; from pathlib import Path; "
                    "assert os.geteuid()!=0; "
                    "assert not Path('/evaluator').exists(); "
                    "assert not Path(sys.argv[1]).exists(); "
                    "Path('public.txt').write_text('edited'); "
                    "Path('created.txt').write_text('written'); print('boundary-ok')",
                    host_path,
                ],
                root / "workspace",
            )
            self.assertEqual(result["exit_code"], 0, result["stderr"])
            self.assertIn("boundary-ok", result["stdout"])
            self.assertEqual((root / "workspace" / "created.txt").read_text(), "written")
            self.assertEqual((root / "workspace" / "public.txt").read_text(), "edited")
            self.assertEqual(private.read_text(), "synthetic-hidden-nonce")
            removed = runtime._call(["inspect", result["container_id"]])
            self.assertNotEqual(removed.returncode, 0)

    def test_actual_native_calibration_capture_and_score(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, proposal, evidence, controls, evaluator = case_inputs.fixtures(
                "native",
                image=os.environ["SESSIONSIFT_TEST_IMAGE"],
                wsl_distro=os.environ.get("SESSIONSIFT_TEST_WSL"),
            )
            draft = prepare(normalize(source), proposal, evidence)
            certificate = calibrate(draft, controls, evaluator)
            self.assertEqual(certificate["body"]["status"], "passed")
            case = qualify(draft, certificate, case_inputs.synthetic_reviews(draft, certificate))
            store = Store(Path(temporary) / "study")
            captured = collect(
                case,
                store,
                lambda packet, files: case_inputs.scripted_reply(packet, files, "native"),
                harness={"id": "native-test", "kind": "synthetic", "version": "1"},
            )
            result = score(store, captured["run_id"], evaluator)
            self.assertEqual(result["outcome"], "SOLVED")

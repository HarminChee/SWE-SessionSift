"""Verify inherited data without importing bundle code.

CLI: use a trusted installed interpreter with -I -B before the script argument.
Library: import this trusted verifier only from a caller that already controls
its interpreter, import paths and installed SDK; then call verify(bundle).
Bundle bytes and self-declared hashes are data, never authority to execute code.
"""

from __future__ import annotations

import sys

if __name__ == "__main__" and (sys.flags.isolated != 1 or sys.flags.dont_write_bytecode != 1):
    raise SystemExit("Isolated CLI startup required: python -I -B verify_inherited.py BUNDLE")

import argparse
import ast
import base64
import binascii
import copy
import hashlib
import json
from pathlib import Path
import zlib

from swe_sessionsift import assets
from swe_sessionsift.contracts import canonical, digest, fields, loads, require
from swe_sessionsift.dataset_packages import Package
from swe_sessionsift.evaluators import NativeCommands
import swe_sessionsift

PUBLIC_ID = "task-a0323bdab8a393aecb8c"
ORIGINAL = "793507135033d9d55a1356ade6fcc716805be8e176f4bd514d96835a3504eca1"
RELEASE = "3b50e7f2c4a0cc003275533290a40ddc2ecf384d6a0dd87d9cd4a53286ee7317"
FRAMEWORK_SHA = "db1e5ec59493a91abfdee8c2ddb3960c74639f83f375f547f29e5349599c72e1"
TRANSPORT_BYTES = 3227
TRANSPORT_SHA256 = "9da9e45ed40c7998b6317e672e80b54456bd64c5458b3752b757a4e1d65fd625"
MAX_CONTROL_BYTES = 64 * 1024 * 1024
IMAGE_ID = "sha256:bbf39cb344bb33c1f2eedb3b45b4a890eecfbac91a4f7bac020a95d4e4ea147e"
ORIGINS = {
    "original-native-controls": {
        "primary_sha256": "d48880ae3c6878a074284a1a4f1e4e9f348e1c8c3008ebcabb35d95a7307895d",
        "collection_sha256": "f8c1e91ad59b7579b5bf5d89cc8d1d342b953c9e425ef11d4379960f078b8d89",
    },
    "original-strict-cold-controls": {
        "primary_sha256": "927023d70e3a8c5d1cf59cca330ec8cee3fd3830485f5a412109b2b909694314",
        "collection_sha256": "891d8f7a8d12252e62693c673ae69936d2a08ba7fff55d221fc106dd12ff9d40",
    },
}
PROBES = {
    "original-native-write-hidden": (
        "9618f69c9c2c9e5f0ba89f64397e226ed3501174730aed5e670e534d0ab68dab",
        "5f52200ceb4b62be7e52f206defa6758a101d447a62a7301700b1de804ba0088",
        "d73cbabaa45b878786367045343e31ef7c1179ab679833a4a842ecfd888c24a1"),
    "original-native-child-permissions": (
        "351cd6d35d8007620ce6b17ada09cdbef7e40bb4846358435fdaf90d481e7729",
        "40e3bbd25c2d8930ba78f1c701065c198e94f7498bc830512f36281d69b28a02",
        "d2702433626195b7a06d2d8649af17686c3ae592f2f431ebced9327a066d1a61"),
    "original-cold-write-hidden": (
        "927023d70e3a8c5d1cf59cca330ec8cee3fd3830485f5a412109b2b909694314",
        "a35299039e546b4991b3ebb2988cfd2e90d47d89da518ceb3863a3ad4975d650",
        "7d8f74bb75bb15027654b00b58e54533e67a48a74714f821ba814c104d4df465"),
    "original-cold-child-permissions": (
        "cc625f2af213763bfaf50a8ee31c24b9bb01a7eaf06e4b491e0ef4c165888032",
        "6e8bde0de002d45163fe373eea19d80b49ac195ef7fc31d2acb1efb7c4a2935a",
        "8fd589524dc0603d69c2c8d4a2f2cb6b2ec638879c63fa7c4b4feb865e7c6eb6"),
}
ROLE_PREFIX = {"instruction": "public/", "input": "input/", "reference": "reference/", "evaluator": "evaluator/"}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def eq(left, right):
    return canonical(left) == canonical(right)

def verified_transport_bytes(raw):
    require(type(raw) is bytes and len(raw) == TRANSPORT_BYTES and sha(raw) == TRANSPORT_SHA256,
            "Transport differs from the independently pinned trusted primary bytes")
    return raw


def expand_original_controls(certificate):
    require(certificate["schema"] == "sessionsift.dataset-package-validation/v2"
            and certificate["control_evidence_transport_only"] is True,
            "Unsupported original control-evidence transport")
    record = fields(certificate["complete_controls"], ("encoding", "bytes", "sha256", "data"))
    require(record["encoding"] == "gzip+base64/canonical-json", "Unknown control evidence encoding")
    size = record["bytes"]
    require(type(size) is int and 0 < size <= MAX_CONTROL_BYTES, "Invalid uncompressed control size")
    require(isinstance(record["data"], str) and len(record["data"]) <= MAX_CONTROL_BYTES * 2,
            "Invalid compressed control size")
    try:
        compressed = base64.b64decode(record["data"], validate=True)
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = decoder.decompress(compressed, size + 1)
    except (binascii.Error, ValueError, zlib.error) as error:
        raise ValueError("Invalid compressed original control evidence") from error
    require(decoder.eof and not decoder.unconsumed_tail and not decoder.unused_data
            and len(raw) == size and sha(raw) == record["sha256"],
            "Complete control evidence bytes, size or stream closure differ")
    controls = loads(raw)
    require(isinstance(controls, list) and canonical(controls) == raw,
            "Original controls must be exact complete canonical JSON")
    summaries = [
        {
            "id": row["id"], "outcome": row["outcome"],
            "criterion_decisions": {key: value["decision"] for key, value in row["criteria"].items()},
            "complete_criteria_sha256": digest(row["criteria"]), "isolation": row["isolation"],
        }
        for row in controls
    ]
    require(certificate["controls"] == summaries, "Control summaries differ from complete original evidence")
    return controls


def read_bound(root, record):
    fields(record, ("path", "bytes", "sha256"))
    assets.relative_path(record["path"])
    raw = root.joinpath(*record["path"].split("/")).read_bytes()
    require(type(record["bytes"]) is int and len(raw) == record["bytes"] and sha(raw) == record["sha256"],
            "Evidence primary-stream binding differs")
    return raw


def symbol(tree, owner, name):
    nodes = tree.body
    if owner is not None:
        selected = [node for node in nodes if isinstance(node, ast.ClassDef) and node.name == owner]
        require(len(selected) == 1, "Unsupported implementation class")
        nodes = selected[0].body
    selected = [node for node in nodes if isinstance(node, ast.FunctionDef) and node.name == name]
    require(len(selected) == 1, "Unsupported implementation function")
    return selected[0]


def implementation(proof):
    fields(proof, ("schema", "sdk_primary_streams", "whole_sdk_path_proof", "scope"))
    require(proof["schema"] == "sessionsift.fixed-sdk-path-proof/v1", "Unknown implementation proof")
    path_proof = proof["whole_sdk_path_proof"]
    fields(path_proof, ("whole_framework_binding", "all_framework_python_files_bound", "method_anchors",
                       "runtime_call_lines", "identity_assignment_lines", "identity_read_only_after_runtime_return",
                       "metadata_readme_not_in_native_context", "stage_rule", "scope"))
    require(path_proof["identity_read_only_after_runtime_return"] is True
            and path_proof["metadata_readme_not_in_native_context"] is True, "Wrong path-proof semantics")
    base = Path(swe_sessionsift.__file__).resolve().parent
    code = {path.name: path.read_bytes() for path in base.glob("*.py")}
    require(digest({name: sha(raw) for name, raw in code.items()}) == FRAMEWORK_SHA,
            "The installed whole SDK implementation is unsupported")
    require({name: sha(raw) for name, raw in code.items()} == proof["sdk_primary_streams"],
            "The exact implementation inventory changed")
    require(sorted(code) == path_proof["all_framework_python_files_bound"], "Incomplete implementation coverage")
    require(NativeCommands().binding() == proof["whole_sdk_path_proof"]["whole_framework_binding"],
            "The installed SDK binding differs")
    trees = {name: ast.parse(raw) for name, raw in code.items()}
    for anchor in proof["whole_sdk_path_proof"]["method_anchors"]:
        fields(anchor, ("file", "symbol", "lines", "ast_sha256"))
        parts = anchor["symbol"].split(".")
        node = symbol(trees[anchor["file"]], parts[0] if len(parts) == 2 else None, parts[-1])
        require([node.lineno, node.end_lineno] == anchor["lines"]
                and sha(ast.dump(node, include_attributes=False).encode()) == anchor["ast_sha256"],
                "The implementation path anchor changed")
    native = symbol(trees["evaluators.py"], "NativeCommands", "evaluate")
    calls = [node for node in ast.walk(native) if isinstance(node, ast.Call) and ast.unparse(node.func) == "runtime.run"]
    reads = [node for node in ast.walk(native) if isinstance(node, ast.Subscript)
             and ast.unparse(node) == "context['evaluation_id']"]
    assigns = [node for node in ast.walk(native) if isinstance(node, ast.Assign) and len(node.targets) == 1
               and ast.unparse(node.targets[0]) == "result['evaluation_id']"]
    require(len(calls) == len(reads) == len(assigns) == 1
            and reads[0].lineno == assigns[0].lineno > calls[0].end_lineno,
            "Execution identity is not proven post-runtime-only")
    require(path_proof["runtime_call_lines"] == [calls[0].lineno, calls[0].end_lineno]
            and path_proof["identity_assignment_lines"] == [assigns[0].lineno, assigns[0].end_lineno],
            "Implementation path location claims differ")
    require([ast.unparse(arg) for arg in calls[0].args] == ["check['argv']", "root / 'submission'"]
            and [(item.arg, ast.unparse(item.value)) for item in calls[0].keywords] == [("evaluator", "root / 'evaluator'")],
            "Unproven actual runtime input path")
    return code


def isolation(observation, mounts):
    expected = {
        "image_id": IMAGE_ID, "network": "none", "read_only_root": True,
        "non_root_user": "65534:65534", "task_code_on_host": False,
    }
    require(observation["image_id"] == IMAGE_ID and eq(observation["isolation"], expected),
            "Wrong original runtime profile")
    witness = observation["isolation_witness"]
    require(witness["image_id"] == IMAGE_ID and witness["user"] == "65534:65534"
            and witness["network"] == "none" and witness["read_only_root"] is True
            and witness["privileged"] is False and eq(witness["bind_readonly"], mounts),
            "Original isolation or mount permissions differ")
    for field, value in (("memory", 536870912), ("memory_swap", 536870912),
                         ("nano_cpus", 1000000000), ("pids_limit", 128)):
        require(type(witness[field]) is int and witness[field] == value, "Original resource isolation differs")
    require(witness["cap_drop"] == ["ALL"] and not witness["cap_add"]
            and any(value in {"no-new-privileges", "no-new-privileges:true"} for value in witness["security_options"])
            and eq(witness["tmpfs"], {"/tmp": "rw,nosuid,nodev,size=128m"}),
            "Original capability/isolation policy differs")


def streams(observation):
    for name in ("stdout", "stderr"):
        raw = base64.b64decode(observation[name + "_base64"], validate=True)
        require(sha(raw) == observation[name + "_sha256"]
                and raw.decode("utf-8", errors="replace") == observation[name], "Original stream binding differs")


def projection(package, files):
    runtime = package.manifest["runtime"]
    evaluator = package.role_files("evaluator")
    return {
        "runtime_constructor": {"image": runtime["image"], "timeout": runtime["timeout"],
                                "memory": "512m", "wsl_distro": "Ubuntu-24.04"},
        "checks": {"package": {"argv": runtime["command"], "pass_codes": [0], "fail_codes": [1]}},
        "criterion_ids": ["package"], "submission": {"answer": "", "files": files}, "evaluator_files": evaluator,
        "asset_materialization_order": {"submission": list(files), "evaluator": list(evaluator)},
        "materialization": {
            "generator": "tempfile.TemporaryDirectory", "prefix": "sessionsift-native-",
            "submission_path": "<fresh_owned_stage>/submission", "evaluator_path": "<fresh_owned_stage>/evaluator",
            "path_values_are_fresh_carriers_not_package_metadata": True,
        },
        "container_profile": {
            "user": "65534:65534", "network": "none", "read_only_root": True,
            "bind_readonly": {"/submission": True, "/evaluator": True},
            "pids_limit": 128, "memory": 536870912, "memory_swap": 536870912, "nano_cpus": 1000000000,
            "cap_drop": ["ALL"], "cap_add": None, "no_new_privileges": True,
            "tmpfs": {"/tmp": "rw,nosuid,nodev,size=128m"}, "entrypoint": runtime["command"][0],
        },
    }


def verify(root):
    root = Path(root).resolve()
    index = loads((root / "evidence-index.json").read_bytes())
    fields(index, ("schema", "release_binding", "files", "certificate"))
    require(index["schema"] == "sessionsift.documentation-inherited-evidence-files/v1", "Unknown evidence index")
    require(index["release_binding"] == RELEASE, "Wrong indexed release")
    actual = assets.capture(root)
    require(set(actual) == set(index["files"]) | {"evidence-index.json"}, "Missing or unindexed public evidence")
    for name, record in index["files"].items():
        fields(record, ("bytes", "sha256"))
        read_bound(root, {"path": name, **record})
    cert = loads(read_bound(root, index["certificate"]))
    require(set(cert) == {
        "schema", "public_id", "release_package_binding", "actually_executed_package_binding",
        "new_binding_native_executions", "new_binding_cold_executions", "evidence_kind",
        "current_runtime", "approval", "source_rights_privacy", "delta", "implementation",
        "ordered_execution_inputs", "origins", "probes", "strict_cold_scope",
        "transport", "notices", "private_primary_reference_policy",
    }, "Unsupported certificate fields")
    require(cert["schema"] == "sessionsift.documentation-inherited-execution/v2"
            and cert["public_id"] == PUBLIC_ID and cert["release_package_binding"] == RELEASE
            and cert["actually_executed_package_binding"] == ORIGINAL, "Wrong certificate identity/origin")
    require(type(cert["new_binding_native_executions"]) is int and cert["new_binding_native_executions"] == 0
            and type(cert["new_binding_cold_executions"]) is int and cert["new_binding_cold_executions"] == 0,
            "A documentation adapter cannot assert new-binding executions")
    require(cert["evidence_kind"] == "INHERITED_ORIGINAL_EXECUTION_NOT_NEW_RELEASE_TEST_SUCCESS",
            "Wrong evidence meaning")
    require(cert["current_runtime"] == {"health": "NOT_ASSERTED", "shared_container_removal": "NOT_ASSERTED"},
            "Historical evidence cannot assert current health or cleanup")
    require(cert["approval"] == {"parent_approval": "NOT_CREATED", "admission_publication": "NOT_GRANTED"},
            "This candidate does not create approval")
    require(cert["source_rights_privacy"]["decision"] == "SEPARATE_PARENT_REVIEW_REQUIRED",
            "Source, rights and privacy are not automatic adapter approvals")
    fields(cert["source_rights_privacy"], ("decision", "source_origin", "source_license", "table_scope", "notice"))
    impl = loads(read_bound(root, cert["implementation"]))
    implementation(impl)
    package = Package(root / "package")
    require(package.identity == RELEASE and package.manifest["id"] == PUBLIC_ID, "Wrong actual release package")
    delta = cert["delta"]
    fields(delta, ("changed_paths_only", "manifest_change_only", "original_manifest", "original_readme",
                   "original_readme_record", "release_readme_record"))
    require(delta["changed_paths_only"] == ["README.md", "package.json"]
            and delta["manifest_change_only"] == "files.README.md", "Unsupported documentation delta")
    old_manifest_bytes = read_bound(root, delta["original_manifest"])
    old_manifest = loads(old_manifest_bytes)
    old_readme = read_bound(root, delta["original_readme"])
    require(digest(old_manifest) == ORIGINAL, "Wrong original manifest origin")
    require(old_manifest["files"]["README.md"]["role"] == package.manifest["files"]["README.md"]["role"] == "metadata",
            "README is not metadata")
    require(old_manifest["files"]["README.md"]["bytes"] == len(old_readme)
            and old_manifest["files"]["README.md"]["sha256"] == sha(old_readme), "Unbound original README")
    require(delta["original_readme_record"] == old_manifest["files"]["README.md"]
            and delta["release_readme_record"] == package.manifest["files"]["README.md"], "Wrong exact README record delta")
    expected_manifest = copy.deepcopy(old_manifest)
    expected_manifest["files"]["README.md"] = package.manifest["files"]["README.md"]
    require(eq(expected_manifest, package.manifest), "A non-README manifest field changed")
    for name, record in old_manifest["files"].items():
        if name == "README.md":
            continue
        raw = assets.bytes_of(package.files[name])
        require(len(raw) == record["bytes"] and sha(raw) == record["sha256"], "Non-README payload changed")
    require(cert["source_rights_privacy"]["source_origin"] == package.manifest["source"]["origin"]
            and cert["source_rights_privacy"]["source_license"] == package.manifest["source"]["license"],
            "Source notices differ")
    for notice in cert["notices"]:
        read_bound(root, notice)
    inputs = loads(read_bound(root, cert["ordered_execution_inputs"]))
    fields(inputs, ("schema", "common_runtime_and_evaluator_inputs", "controls", "all_payloads_and_per_control_order_explicit"))
    require(inputs["schema"] == "prodbench.factored_complete_execution_input_projection/v2"
            and len(inputs["controls"]) == len(package.manifest["controls"]) == 58, "Incomplete ordered input view")
    projections = []
    for control, retained in zip(package.manifest["controls"], inputs["controls"], strict=True):
        fields(retained, ("id", "submission", "asset_materialization_order", "full_execution_inputs_sha256"))
        files = package.control_files(control)
        actual_inputs = projection(package, files)
        restored = {**inputs["common_runtime_and_evaluator_inputs"], "submission": retained["submission"],
                    "asset_materialization_order": retained["asset_materialization_order"]}
        require(control["id"] == retained["id"] and eq(actual_inputs, restored)
                and digest(actual_inputs) == retained["full_execution_inputs_sha256"], "Native inputs or modes changed")
        projections.append(actual_inputs)
    require(cert["transport"]["path"] == "native_certificate_transport_v1.py", "Unexpected transport artifact")
    transport_bytes = verified_transport_bytes(read_bound(root, cert["transport"]))
    require(set(cert["origins"]) == set(ORIGINS), "Missing, additional or wrong original origin")
    all_containers = set()
    for name, origin in cert["origins"].items():
        fields(origin, ("actually_executed_package_binding", "private_primary_receipt", "original_collection_header",
                        "original_collection_canonical_sha256", "control_transport",
                        "original_host_evaluation_identifiers", "original_runtime_identifiers"))
        fields(origin["private_primary_receipt"], ("sha256", "bytes"))
        require(origin["actually_executed_package_binding"] == ORIGINAL
                and origin["private_primary_receipt"]["sha256"] == ORIGINS[name]["primary_sha256"],
                "Wrong original execution origin")
        carrier = loads(read_bound(root, origin["control_transport"]))
        fields(carrier, ("schema", "origin_id", "original_package_binding", "controls", "meaning",
                         "complete_controls", "control_evidence_transport_only"))
        require(carrier["original_package_binding"] == ORIGINAL and carrier["origin_id"] == name,
                "Control carrier relabelled as the release")
        controls = expand_original_controls(carrier)
        require(len(controls) == 58, "Incomplete original control coverage")
        restored_collection = {**origin["original_collection_header"], "observations": [row["original_observation"] for row in controls]}
        require(digest(restored_collection) == ORIGINS[name]["collection_sha256"]
                == origin["original_collection_canonical_sha256"], "Original complete outcome/reason collection changed")
        if name == "original-native-controls":
            wire = (json.dumps(restored_collection, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
            require(sha(wire) == ORIGINS[name]["primary_sha256"], "Original native receipt primary stream is not reconstructible")
        require(restored_collection["status"] == "passed" and restored_collection["package_binding"] == ORIGINAL,
                "Original collection did not pass under its original identity")
        for definition, public_row, actual_inputs in zip(package.manifest["controls"], controls, projections, strict=True):
            fields(public_row, ("id", "outcome", "criteria", "isolation", "original_evaluation_id",
                                "original_submission_id", "original_evaluator_files_id", "original_observation"))
            original = public_row["original_observation"]
            result = original["result"]
            native = result["native"]
            require(original["control"] == public_row["id"] == definition["id"] and original["matched"] is True,
                    "Wrong or duplicated original control")
            require(result["package_binding"] == ORIGINAL and result["package_id"] == PUBLIC_ID,
                    "Original result identity relabelled")
            require(eq(public_row["criteria"], result["criteria"]) and public_row["outcome"] == result["outcome"]
                    and eq(public_row["isolation"], native["isolation_witness"]), "Substantive original evidence changed")
            submission = actual_inputs["submission"]
            old_eval = digest({"package": ORIGINAL, "submission": submission, "origin": "native_package_check"})
            require(native["evaluation_id"] == old_eval
                    and native["submission_id"] == result["submission_binding"] == digest(submission)
                    and native["evaluator_files_id"] == digest(actual_inputs["evaluator_files"]),
                    "Execution/submission/evaluator identity is wrong or relabelled as target")
            require(public_row["original_evaluation_id"] == old_eval
                    and public_row["original_submission_id"] == native["submission_id"]
                    and public_row["original_evaluator_files_id"] == native["evaluator_files_id"],
                    "Public original IDs changed")
            streams(native)
            isolation(native, {"/submission": True, "/evaluator": True})
            require(native["argv"] == package.manifest["runtime"]["command"], "Original actual command changed")
            protocol = loads(native["stdout"])
            require(protocol["schema"] == "sessionsift.native-checks/v1"
                    and len(protocol["checks"]) == len(package.manifest["checks"]), "Incomplete substantive checker output")
            decisions = {}
            for check in protocol["checks"]:
                require(check["id"] not in decisions and type(check["passed"]) is bool, "Invalid original decision")
                decisions[check["id"]] = {"decision": "satisfied" if check["passed"] else "violated", "reason": check["reason"]}
            require(set(decisions) == {row["id"] for row in package.manifest["checks"]}
                    and eq(decisions, result["criteria"]), "Original reasons/criteria are incomplete or changed")
            solved = all(row["decision"] == "satisfied" for row in decisions.values())
            require(result["outcome"] == ("SOLVED" if solved else "UNSOLVED") == definition["expected"]
                    and type(native["exit_code"]) is int and native["exit_code"] == (0 if solved else 1),
                    "Original control outcome/exit differs")
            if definition["kind"] == "replace":
                require(decisions[definition["target"]]["decision"] == "violated", "Original negative missed its target")
            require(native["container_id"] not in all_containers, "Borrowed/reused original container capture")
            all_containers.add(native["container_id"])
    require(len(all_containers) == 116, "Incomplete independent original execution sets")
    require(len(cert["probes"]) == 4, "Missing original probes")
    require({probe["id"] for probe in cert["probes"]} == set(PROBES), "Wrong or duplicated original probe")
    for probe in cert["probes"]:
        fields(probe, ("id", "evidence_kind", "actually_executed_package_binding", "private_primary_receipt",
                       "original_observation_canonical_sha256", "complete_public_observation",
                       "expected_mounts", "expected_observed_values", "private_fields_not_published",
                       "public_invocation_projection", "invocation_privacy", "new_binding_probe_execution"))
        fields(probe["private_primary_receipt"], ("sha256", "bytes"), ("json_pointer",))
        privacy = probe["invocation_privacy"]
        fields(privacy, ("reason", "original_argv_canonical_sha256",
                         "original_program_utf8_sha256", "argument_count", "withheld_argument_positions"))
        require(probe["evidence_kind"] == "ORIGINAL_PROBE_PUBLIC_PROJECTION"
                and probe["actually_executed_package_binding"] == ORIGINAL
                and probe["private_fields_not_published"] is True, "Probe relabelled or private projection unclear")
        observation = probe["complete_public_observation"]
        fields(observation, ("exit_code", "image_id", "container_id", "owner", "isolation_witness",
                             "stdout", "stderr", "stdout_base64", "stderr_base64",
                             "stdout_sha256", "stderr_sha256", "isolation"))
        expected_primary, expected_original, expected_public = PROBES[probe["id"]]
        require(probe["private_primary_receipt"]["sha256"] == expected_primary
                and probe["original_observation_canonical_sha256"] == expected_original
                and digest(observation) == expected_public, "Original probe projection or origin changed")
        argv = probe["public_invocation_projection"]
        expected_withheld = [3] if probe["id"].endswith("write-hidden") else []
        require(privacy["withheld_argument_positions"] == expected_withheld
                and len(argv) == privacy["argument_count"] == (4 if expected_withheld else 3),
                "Private invocation omission scope differs")
        require(argv[:2] == ["node", "-e"] and isinstance(argv[2], str)
                and sha(argv[2].encode()) == privacy["original_program_utf8_sha256"],
                "Safe original probe program must remain complete")
        for position in expected_withheld:
            fields(argv[position], ("kind", "bytes", "sha256"))
            require(argv[position]["kind"] == "private-host-sentinel-argument"
                    and type(argv[position]["bytes"]) is int and argv[position]["bytes"] > 0
                    and isinstance(argv[position]["sha256"], str) and len(argv[position]["sha256"]) == 64
                    and all(char in "0123456789abcdef" for char in argv[position]["sha256"]),
                    "Private sentinel argument commitment is invalid")
        if not expected_withheld:
            require(all(isinstance(item, str) for item in argv)
                    and digest(argv) == privacy["original_argv_canonical_sha256"]
                    and digest({**observation, "argv": argv}) == expected_original,
                    "The fully public original permission probe cannot be reconstructed")
        streams(observation)
        isolation(observation, probe["expected_mounts"])
        require(observation["exit_code"] == 0 and observation["stderr"] == ""
                and eq(loads(observation["stdout"]), probe["expected_observed_values"]), "Original probe did not pass")
        require(probe["new_binding_probe_execution"] is False, "Fabricated new-binding probe")
    fields(cert["strict_cold_scope"], ("evidence_kind", "actually_executed_package_binding",
           "private_primary_guard_receipt", "original_guard_program_sha256", "original_standard_runner_sha256",
           "private_path_role_record_sha256", "original_path_relations", "original_in_author_tree_read_exception",
           "original_python_isolated_mode", "original_author_read_guard_installed",
           "original_author_workspace_access_attempts", "original_actual_negative_author_read_denied",
           "original_unplanned_author_reads", "private_path_preimages_published", "private_relation_reaudit",
           "current_runtime_claim"))
    require(cert["strict_cold_scope"]["original_in_author_tree_read_exception"] == []
            and cert["strict_cold_scope"]["current_runtime_claim"] is False
            and cert["strict_cold_scope"]["private_path_preimages_published"] is False,
            "Strict-cold scope is misrepresented")
    scope = cert["strict_cold_scope"]
    fields(scope["private_primary_guard_receipt"], ("sha256", "bytes"))
    require(scope["evidence_kind"] == "ORIGINAL_STRICT_COLD_SCOPE_PUBLIC_PROJECTION"
            and scope["actually_executed_package_binding"] == ORIGINAL
            and type(scope["original_python_isolated_mode"]) is int and scope["original_python_isolated_mode"] == 1
            and scope["original_actual_negative_author_read_denied"] is True
            and scope["original_author_read_guard_installed"] is True
            and scope["original_author_workspace_access_attempts"] == []
            and type(scope["original_unplanned_author_reads"]) is int and scope["original_unplanned_author_reads"] == 0,
            "Wrong original strict-cold identity or scope")
    return {
        "schema": "sessionsift.documentation-inherited-evidence-verification/v1",
        "status": "PUBLIC_DATA_CONSISTENCY_VERIFIED_NOT_NEW_EXECUTION_OR_APPROVAL",
        "release_package_binding": RELEASE, "actually_executed_package_binding": ORIGINAL,
        "complete_original_control_records": 116, "ordered_execution_input_projections": 58,
        "complete_original_probe_projections": 4, "new_binding_native_executions": 0,
        "new_binding_cold_executions": 0, "current_runtime_health": "NOT_ASSERTED",
        "parent_approval": "NOT_CREATED",
        "transport_primary_stream_sha256": sha(transport_bytes),
        "bundle_transport_executed_or_imported": False,
        "cli_startup_contract": "Trusted installed interpreter with -I -B",
        "library_call_contract": "Trusted caller establishes safe imports before importing the verifier.",
        "private_receipt_authenticity_and_projection_authorization": "Separate parent review; hashes are commitments, not access to withheld preimages.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    def data_only(event, values):
        if event in {"subprocess.Popen", "os.system", "os.posix_spawn", "socket.connect", "socket.bind", "socket.getaddrinfo"}:
            raise PermissionError("This verifier is data-only")
    sys.addaudithook(data_only)
    print(json.dumps(verify(args.bundle), ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    main()

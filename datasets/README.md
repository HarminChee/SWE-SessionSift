# Curated evaluation packages

This directory is separate from the framework's synthetic examples and from
private research archives. Only individually reviewed, rights-cleared packages
belong here. A question count, a directory or a successful hash check is not a
claim that a task is runnable.

Use [index.json](index.json) as the current version catalogue. Superseded package
directories and certificates are retained for reproducibility, not counted as
additional tasks or treated as current runtime approval.

Each package contains an anonymous ID, the complete selected request and inputs,
a substantive reference, task-specific acceptance, attribution and a pinned
runtime or review consumer. Synthetic upstream requests are explicitly labeled;
they are not represented as requests from verified human users.
Package v3 also pins the actual framework and evaluator source bytes. Use the
repository revision accompanying the package; changing the implementation
requires an explicit new package validation, not editing an old expected hash.
Git preserves dataset file bytes without line-ending conversion. Do not
normalize a package's text after calibration: its hashes bind the exact bytes.
Original request text can contain meaningful Markdown line breaks, and captured
source inputs include code, patches and diff context whose whitespace is part
of the frozen evidence. Source-bound test projections also preserve separator
lines. Their scoped Git whitespace rules do not alter the framework or evaluator
code's formatting checks, or normalize any captured payload bytes.

Large native validation certificates may use
`sessionsift.dataset-package-validation/v2`. Their readable control summaries
are accompanied by `complete_controls`: deterministic gzip/base64 of the entire
canonical control array, with its uncompressed byte count and SHA-256. This is
lossless transport only: original decisions, full reasons and isolation evidence
remain present. Decode with the standard-library `base64`, `gzip` and `json`
modules, verify size/hash, and compare the summaries before consuming the evidence.
It does not change the task, evaluator, controls or their recorded outcomes.

### Documentation-only native releases

An entry may explicitly declare
`validation_kind: documentation_only_inherited_original_execution`.
Its separate `sessionsift.native-documentation-release-validation/v1` admission
record binds the release package, the package actually executed, and a complete
public evidence bundle. Only README metadata changed; the original task, inputs,
reference, evaluator, criteria, control submissions and native execution inputs
remain identical under the pinned implementation.

This is not a new-binding native or cold run. Original package/evaluation IDs,
full control reasons, captured streams and isolation records remain unchanged.
The two original execution sets are retained separately; each logical control
is counted once, not twice. No current runtime-health or container-cleanup claim
is inferred. Private host-path arguments remain exact commitments, with their
preimages reviewed separately and not distributed.

Use the exact package path from the index; an evidence-bundled entry can point
to a nested `package` directory. From a trusted checkout and installed SDK, the
bundle's data-only verifier can be run without Docker:

```sh
python -I -B BUNDLE/verify_inherited.py BUNDLE
```

The verifier uses its independently pinned implementation, never imports code
from the supplied transport artifact, and rejects non-isolated CLI startup.
Data consistency alone is not source/rights/privacy approval: the dataset
index's separate admission record provides that decision. Normal `check` and
`self-test` commands still perform real native execution when a user explicitly
runs them in an authorized, healthy environment.

## Obtain the published packages

The current packages are on the publication branch, not necessarily on `main`:

```sh
git clone --branch dataset-release-20261212 https://github.com/HarminChee/SWE-SessionSift.git
cd SWE-SessionSift
```

Read each entry's `evaluation_mode` in `index.json`:

- `native_automated`: executable task-specific checks and declared controls.
- `operator_semantic_review`: source-bound questions requiring an explicit
  operator judgment. These are **not automatically graded coding tasks**.

Do not combine native control results with operator-supplied semantic decisions
as though they were the same measurement. Both formats preserve their source
origin, including the distinction between conversation-derived and simulated
requests.

## Native automated packages

Install this repository with Python 3.10 or newer:

```sh
python -m pip install -e .
```

Read the package's `runtime.image`, then explicitly obtain that exact digest
from its official registry. The framework never pulls an image implicitly.
For the Node 22 Linux/amd64 profile:

```sh
docker pull --platform linux/amd64 docker.io/library/node@sha256:bbf39cb344bb33c1f2eedb3b45b4a890eecfbac91a4f7bac020a95d4e4ea147e
```

For Python-only packages, the exact official Python 3.12.10 image is:

```sh
docker pull --platform linux/amd64 docker.io/library/python@sha256:97983fa8cc88343512862c62307159a82261c3528dc025f79e5a3f7af43e50b4
```

Some Node tasks use a Python test harness. Their official full Node image
contains Node 22.23.3 and Python 3.11.2, both checked through actual non-root
entrypoints:

```sh
docker pull --platform linux/amd64 docker.io/library/node@sha256:d05fa967fa1bbe6ba4fb48f9d4c55b5e6a8c8300aedb6b99a11c248a877d7bee
```

Select the image recorded in the individual package, not an arbitrary image
from this list. The harness language does not change the requested program
language. A Python-harness package can still require a Node.js deliverable.
Retained source clarifications remain explicit; these profiles do not claim
to replay the historical initial-only interaction.

Use an actual package directory in place of `PACKAGE`:

```sh
python -m swe_sessionsift.dataset_packages verify PACKAGE
python -m swe_sessionsift.dataset_packages prepare PACKAGE --workspace FRESH_WORKSPACE
python -m swe_sessionsift.dataset_packages check PACKAGE --workspace SUBMISSION_WORKSPACE
python -m swe_sessionsift.dataset_packages self-test PACKAGE --output NEW_RECEIPT.json
```

On Windows, add `--wsl-distro Ubuntu-24.04` to execution commands when Docker
is provided by that explicitly selected WSL distribution.

`prepare` creates a fresh workspace containing only public input files and
prints the actual request. Give those to the agent, not the package directory.
Do not mount reference answers, evaluator files or controls in the agent's
filesystem. `check` consumes the actual resulting file snapshot and runs the
evaluator through the framework's shared offline Docker backend. The host
remains responsible for isolating the agent client and its credentials.

`verify` checks only the exact file inventory and hashes. `self-test` actually
runs the reference, harmless whitespace and declared implementation equivalents, unchanged input and
task-specific incorrect submissions. A failed control stops the check and
returns a nonzero CLI exit. Infrastructure errors remain distinct from
incorrect submissions. Save execution receipts outside the immutable package.

## Operator-reviewed questions

The catalogue's `--cli-v2` package paths repair an old `review-packet` CLI defect:
the old command wrote its packet and then raised `KeyError: status`. Those old
directories/certificates remain unchanged, but are superseded by the
[versioned repair record](validation/operator-cli-repair-v1.json).
The repair changes only CLI completion handling, not packet schemas, source,
references, rubric semantics or operator decisions. The current replacements
have independently replayed `verify`, `prepare`, `review-packet` and `check`.

Packages using `sessionsift.semantic-review-package/v1` preserve the original
question, reference and task-specific rubric. Their consumer is byte-bound along
with the SDK. It reads data only; it does not run a Candidate's program or call a
model provider. Use the consumer included in the selected package:

```sh
python PACKAGE/evaluator/review.py verify PACKAGE --output VERIFY.json
python PACKAGE/evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output PREPARE.json
python PACKAGE/evaluator/review.py review-packet PACKAGE --answer CANDIDATE_WORKSPACE/answer.txt --evaluation-id EVAL_ID --origin submission --output HOST_PACKET.json
python PACKAGE/evaluator/review.py check PACKAGE --answer CANDIDATE_WORKSPACE/answer.txt --assessment HOST_ASSESSMENT.json --evaluation-id EVAL_ID --origin submission --output RESULT.json
```

On Windows, the corresponding script path is `PACKAGE\evaluator\review.py`.
Keep result files outside the immutable package, and the host packet and
assessment outside the Candidate answer directory. `prepare` exposes only the
task and declared source inputs, not the reference or rubric.

The operator reads the complete actual answer and source context, then fills the
bound `assessment_template` in the review packet. Null/empty template fields
are deliberately invalid. Every criterion needs a decision and substantive
reason; positive content claims require an exact span of the **actual answer**.
The reference is never substituted for the submitted answer.

Newer bound consumers also expose per-criterion `evidence_options`. A rubric can
permit whole-answer noncontradiction or absent-condition evidence without
inventing a quotation or requiring an unasked disclaimer. Those variants are
restricted to their host-bound criterion kind; they can never satisfy required
positive content. Always use the exact consumer shipped with the package, not
an unrelated version's receipt or template.

Without an assessment, `check` returns `OPERATOR_REVIEW_REQUIRED` with outcome
`NOT_EVALUABLE` and exit code 3. Malformed or mismatched review bindings exit 2.
A valid explicit assessment yields `SOLVED`, `UNSOLVED` or `NOT_EVALUABLE`.
Protocol-control tests validate these bindings and transitions; they do not
constitute automatic semantic judgments or certify reviewer identity or
independence. This preserves the original human-assisted acceptance mode rather
than inventing a keyword grader or new model evaluations.

## Boundaries

- Runtime dependencies must be pinned and available. Setup can require access
  to an official registry; evaluation itself has no network.
- Native checks are finite, explicit task-specific checks, not proofs against
  every possible malicious submission.
- These packages do not manufacture independent reviewer approvals or
  historical R5/R6 results. They are not automatically qualified-case envelopes
  under the framework's separate construction protocol.
- Repository MIT licensing does not relicense third-party data or references.
  Follow each package's attribution and license. Do not remove legally
  required upstream notices in the name of anonymization.
- Conversation-source families retain separate package directories and source
  identities. The selected DataClaw/MFEM question has MIT request data and
  separately BSD-3-Clause code, with both MFEM LICENSE and NOTICE retained.
  That case-specific clearance does not extend to other DataClaw records or
  raw transcripts; a primary request-data license never relicenses source code.
- Anonymous local IDs and removal of personal paths do not guarantee that
  distinctive public source content cannot be matched to its original source.
- Raw transcripts, native session IDs, private crosswalks, provider captures,
  private recovery receipts and internal product Cases are not distribution
  inputs.

The dataset package API lives in `src/swe_sessionsift/dataset_packages.py`.
It reuses the existing asset validation, Docker isolation, native evaluator
and outcome aggregation rather than introducing a host-shell fallback.

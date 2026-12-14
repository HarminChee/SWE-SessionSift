# Python and extension interfaces

All CLI and MCP entry points call the modules under `swe_sessionsift`. There is
no second implementation in the skill.

## End-to-end Python

Start with the [case construction walkthrough](quickstart.md). The SDK uses the
same JSON records as the CLI. To inspect an authorized session locally, run
the following in the private directory that contains `source.json`.

```python
from pathlib import Path

from swe_sessionsift.contracts import loads
from swe_sessionsift.sources import anchors, normalize

source = loads(Path("source.json").read_bytes())["source"]
session = normalize(source)
for event in anchors(session):
    print(event["event_id"], event["human_attested"])
```

Use `adapt(source, layout)` from the same module for mapped native exports.

## Register trusted host extensions

An explicitly installed Python distribution can register:

```toml
[project.entry-points."swe_sessionsift.adapters"]
my-export = "my_extension:adapt_export"
[project.entry-points."swe_sessionsift.harnesses"]
my-agent = "my_extension:make_harness"
[project.entry-points."swe_sessionsift.evaluators"]
my-evaluator = "my_extension:make_evaluator"
```

Task input cannot import an arbitrary module. The host explicitly selects an
installed entry point. Extensions execute as trusted host code and can access
the host; do not install untrusted plugins or describe them as sandboxed.

## Source adapter

`adapt_export(source: dict) -> canonical_session` must return the result of
`normalize`. Decode actual native text and roles; preserve request-time
ordering and distinguish human requests from subagent dispatches. Do not
promote generated summaries or historical solutions into user instructions.
Unsupported data must produce an explicit hold, not an invented empty field.

## Candidate harness

The factory returns:

```python
from swe_sessionsift.plugins import Harness


def respond(public_turn, files):
    # Your authenticated agent adapter receives only public data here.
    # Return the actual final text and full resulting portable file snapshot.
    raise NotImplementedError("Connect your approved agent service")


def make_harness():
    return Harness("my-agent", "pinned-adapter-and-model-version", "agent", respond)
```

The callback receives the conversation prefix, current turn, public scope and
file inventory, plus a separate public file map. Earlier replies are included
in the prefix: do not send them twice to a stateful provider. The final reply
is scored; every turn is retained.

Return `{answer, files}`. Do not fabricate command outputs or successful tests.
Use the candidate MCP/Docker backend for task-code execution rather than a host
subprocess. Large repositories should use bounded MCP reads rather than place
the whole file map into a model prompt. Preflight the complete input and output
reserve against the selected model; this package cannot infer a provider window.

Choose `kind="replay"` when replaying stored replies. Reserve `kind="agent"`
for an agent run and retain the original receipts.

## Custom evaluator

Subclass `Evaluator`, declare a versioned `evaluator_id`, and implement
`evaluate(context) -> {criteria, details}`. Every criterion needs a
`decision` (`satisfied`, `violated`, `not_decidable`) and substantive `reason`.
The framework derives the aggregate outcome.

The context contains original requirements, typed claims, independent evidence,
actual submission, host observations, frozen configuration and a stable
`evaluation_id` / `input_id`. Do not replace what the candidate actually said
with supplied GT. Treat source and answer content as untrusted evidence.

The default binding hashes the framework and evaluator's source module.
If an extension relies on other code, configuration or dependencies, override
`binding()` to include their immutable identities. This binding is checked
against calibration before formal grading. It is not a signature or a proof
of a reproducible external service.
Implement `preflight(draft)` for readiness/configuration checks that must happen
before any Candidate exposure. It must not dispatch a model. `run` loads and
checks the evaluator first, and scoring repeats the binding check.

Raise `InfrastructureError` for transport/runtime failure. Return
`not_decidable` only for real evaluator-evidence insufficiency or unresolved
interpretation, not an answer's missing required content.

## Two model judges

Implement `check_coverage` and `check_contradictions` in the host. The first
checks whether the answer covers the required claim. The second checks for
conflicts with the evidence. Give each role the same frozen context and keep
the other verdict private. Set both version strings to precise model and
adapter identifiers. Register this factory under `builtin/two-judges-v1` in
the `swe_sessionsift.evaluators` entry point group.

```python
from swe_sessionsift.evaluators import TwoJudges


def make_evaluator():
    return TwoJudges(
        {"coverage": check_coverage, "contradiction": check_contradictions},
        versions={"coverage": coverage_version, "contradiction": contradiction_version},
    )
```

Each adapter call covers one criterion and one atomic claim. The framework
sends the answer, changed files, that criterion, its claim, approved evidence
lines and any corresponding `config.alternatives[claim_id]`. Original line
numbers are preserved by blanking unrelated source lines. Each call has a
distinct binding for the evaluation, criterion, claim and role. The two roles
receive identical input and cannot see each other's verdicts.

Return one criterion in the following shape.

```json
{
  "input_id": "HOST_BOUND_INPUT_ID",
  "criteria": {
    "C1": {
      "decision": "satisfied",
      "reason": "The actual answer covers the source requirement.",
      "evidence": [{"source": "spec", "start": 1, "end": 1, "quote": "actual source text"}],
      "submission": [{"source": "answer", "start": 1, "end": 1, "quote": "actual answer text"}]
    }
  }
}
```

Bind `input_id` in the **host adapter**, not by making the model transcribe a
hash. Submission citations can use `file:relative/path` for UTF-8 files.
For `satisfied` or a contradiction marked `violated`, cite both authorized
evidence and actual submission text. For an omission, use `violated`, cite the
source obligation, set `submission` to an empty list and add `omitted_claim`
with the exact current claim ID. A disagreement yields `not_decidable`.
A criterion passes only if both roles support every associated claim.
Archive prior studies with their original framework and adapter versions.
Recalibrate before using the per-claim protocol with a new study.
Exact configured criterion IDs are required; duplicate JSON keys must be
rejected before adapter return.

For calibration, supply `--study .sessionsift/qualification` or assign a
`Store` to `evaluator.store` in Python. Model-mode Judges refuse to execute
without it. Each role is reserved before invocation and captured before
validation. Matching captured records replay; failed/incomplete slots refuse
another call. This captures the adapter's returned record, not automatically
its underlying provider's raw HTTP exchange. Retain that raw transport in your
authorized host adapter when your study requires it; never persist auth headers.

## Versioning

The host pins the framework code and evaluator during calibration. Keep the
original code and study together for auditing. Rebuild and recalibrate cases
in a fresh study when changing implementations.

# SWE-SessionSift

**Turn software conversations into source-bound tasks, qualify their evaluators,
and capture and grade agent runs.** One Python core, a JSON CLI, separate curator
and candidate MCP servers, and an installable Agent Skill.

[中文说明](README.zh-CN.md) · [Protocol](docs/protocol.md) ·
[Agent integration](docs/agents.md) · [Extensions](docs/extensions.md)

```text
session + explicit provenance
  -> normalize -> select an episode -> recover requirements / evidence / criteria
  -> materialize public inputs -> calibrate -> two independent host reviews
  -> qualified immutable case -> public-only candidate -> durable capture
  -> separately claimed evaluation -> outcome + auditable receipts
```

**0.3.1** is a maintenance release with the reviewed correctness fixes.
The published `v0.3.0` tag and archives remain unchanged. This is not the old 0.1 SDK or
0.2 portable text-validation package, and does not import their private research
artifacts. See [the release boundary](docs/release-boundary.md).

## Try it in two minutes

Python 3.10+ is required. The core uses only the standard library.

```sh
git clone https://github.com/HarminChee/SWE-SessionSift.git
cd SWE-SessionSift
python -m pip install -e .
swe-sessionsift demo --profile answer --output demo-output
```

The command performs **normalization, recovery, profile-bound calibration,
review binding, qualification, candidate capture, scoring and audit**. It writes
the full inspectable chain into the new output directory and prints `SOLVED`.
Use a different directory for another run: existing artifacts are never replaced.

**The demo uses a scripted candidate and explicitly synthetic reviewer records.
It makes zero model calls and is not a benchmark result.**

Try actual file delivery and a staged interaction:

```sh
swe-sessionsift demo --profile files --output demo-output/files
swe-sessionsift demo --profile multi-turn --output demo-output/multi-turn
```

The file demo has a literal artifact requirement, not a keyword-based code oracle.
For a real code-behavior check, use the optional [native demo](#native-code-tasks).

## Use it with an agent

Install the optional MCP SDK:

```sh
python -m pip install -e ".[mcp]"
```

The checkout already contains the skill. From **another workspace**, run
`swe-sessionsift install-skill --to .agents/skills` to install it there.
The install command refuses to overwrite customizations.
Copying the skill directory also works with clients supporting Agent Skills.

Add a **curator** MCP server to your client:

```json
{
  "mcpServers": {
    "sessionsift-curator": {
      "command": "swe-sessionsift-mcp",
      "args": ["--role", "curator"]
    }
  }
}
```

The curator can describe the full contract, normalize input, identify anchors, prepare a draft and inspect
review packets. It cannot approve itself, execute a candidate or access arbitrary
host files. In VS Code, use `servers` instead of `mcpServers`; a ready example is
in [examples/mcp.vscode.json](examples/mcp.vscode.json).

For a **candidate**, launch a separate server:

```sh
swe-sessionsift-mcp --role candidate --case private-case.json --study .sessionsift/run
```

It exposes `get_task`, bounded `read_file`, scoped `write_file` / `delete_file`,
and `submit`. Only the current request and released files are visible. The
candidate cannot read the rubric, calibration, references, reviewers or later
turns, and cannot score itself. Add a pinned `--image` to enable isolated
`run_command`; there is **no host-shell fallback**.

The server writes protocol messages only to stdout. Keep curator and candidate
connections in separate agent contexts. [Complete setup and workflow](docs/agents.md).

**MCP is a capability surface, not a sandbox for the entire agent client.**
Allow the candidate only its candidate-server tools. Disable other filesystem,
terminal, curator and unrelated MCP tools, and keep private files out of its
workspace, open editors, attachments and automatic context. This server cannot
prevent a separately granted host tool from reading hidden material.

## What is included?

| Layer | Implemented behavior |
| --- | --- |
| Intake | Explicit native JSON field/role adapters; exact local Git object snapshots; text and binary regular files |
| Recovery | Human-origin attestation, original request order, episode predicates, requirements, typed claims, bounded citations, coverage and public/private separation |
| Qualification | Profile-bound controls, including native early-exit/spoof negatives; two version-bound host review attestations |
| Delivery | Answer or full file snapshot; scoped edits; single-turn or justified staged input release |
| Execution | Python harness plugins or a candidate MCP server; digest-pinned offline Docker commands; no task code on the host |
| Evaluation | JSON/literal-file/mode checks, host-judged native Python behavior, custom native commands, or two source/submission-citing Judge adapters |
| Operations | Private immutable artifacts, SQLite transactional once-only claims, capture integrity, separately claimed grading and explicit failure states |
| Agent access | CLI, Python API, MCP 2.x and an Agent Skill, all using the same functions |

No provider, model, dataset, local repository layout or credential is hardcoded.
Bring authorized data and explicitly installed model/Judge adapters.

## Native code tasks

Prepare a local Python image and resolve its immutable identity:

```sh
docker pull python:3.12-slim
docker image inspect python:3.12-slim --format '{{.Id}}'
swe-sessionsift demo --profile native --image sha256:YOUR_IMAGE_ID --output demo-output/native
```

Replace `sha256:YOUR_IMAGE_ID` with the full ID printed by Docker. The framework
does not pull images automatically. The native example changes a Python function.
A trusted host compares actual return data from isolated executions; a zero exit
alone is not success. Expected values are never mounted into the submitted-code
process. The profile must also reject `SystemExit(0)`, `os._exit(0)` and forged
stdout controls. Saved observations replay without executing submitted code.
Custom command checkers are a separate profile and need their own adversarial
validity checks.

Images need the task's toolchain and dependencies already installed. Containers
have no network, no added capabilities, a non-root user, a read-only root and
bounded CPU, memory, process count and time. Windows users with Docker in WSL can
add `--wsl-distro DISTRO_NAME`; no distro or machine path is embedded in the code.
Candidate file execution uses a fresh owned Docker volume and archive transport,
not Windows host mode guesses. Its command root is `/workspace/source`; changed
and newly executable files are captured from the native filesystem.

## Work with your own sessions

The [protocol guide](docs/protocol.md) defines every input and exit status.
[examples/python_workflow.py](examples/python_workflow.py) is an executable
Python walkthrough. The demo output provides complete synthetic JSON records
for every stage; edit a **new copy**, never an admitted case.

```sh
swe-sessionsift example --profile files --output construction-request.json
swe-sessionsift prepare --input construction-request.json --output draft.json
```

For your own authorized data, use the same envelopes:

```sh
swe-sessionsift normalize --input source-request.json --output session.json
swe-sessionsift prepare --input construction-request.json --output draft.json
swe-sessionsift calibrate --evaluator builtin/json-fields-v1 --input controls-request.json --output calibration.json
swe-sessionsift review-packet --input review-request.json --output review-packet.json
swe-sessionsift qualify --input qualification-request.json --output case.json
```

Each `*-request.json` is an envelope with the fields documented in the protocol,
not a path masquerading as inline evidence. Review the full packet in **two
separate authenticated roles** before providing review records.

Run a trusted harness and then inspect its durable result:

```sh
swe-sessionsift run --case case.json --study .sessionsift/study --harness my-agent --evaluator my-evaluator
swe-sessionsift status --study .sessionsift/study
swe-sessionsift audit --study .sessionsift/study --run-id RUN_ID
```

Plugin names are explicitly installed entry points, not Python code supplied by
a case. Native execution is isolated; **host plugins themselves are trusted
code**, not sandboxed. [How to write an extension](docs/extensions.md).

`run` checks the frozen evaluator binding and its readiness before claiming or
exposing a Candidate. The default `audit` must return `score_verified`; use
`--capture-only` only when you intentionally do not certify a score.
MCP initialization and tool discovery do not claim a Case. Its one-shot allowance
and time budget begin on first task access, not when the client lists tools.

## Guarantees and limits

- A session is not automatically a task; a valid draft is not an approved case.
- Historical assistant prose or patches are not automatically independent truth.
- Case, calibration, evaluator, submission and evaluation-slot bindings are
  checked. Changing an answer cannot reset a grading allowance.
- Model Judge adapters require a durable study ledger. Each role's reply is
  captured before validation; an already captured first reply survives a
  second-role failure and is never regenerated on replay.
- `SOLVED`, `UNSOLVED`, `NOT_EVALUABLE` and `INFRA_ERROR` are distinct. Malformed
  candidate output and interrupted capture stay explicit ledger failures.
- A reservation or tool response is not proof of an actual model call or of
  the model understanding evidence. Synthetic and replay runs remain labelled.
- Hashes detect drift, not authenticity. Reviewer names are host attestations,
  not authentication. Hosts must enforce role identity, independence and data
  rights. Calibration tests supplied controls, not every possible answer.
- Privacy pattern checks are a conservative hold, **not complete anonymization**.
  Do not commit real sessions, private cases, credentials or run artifacts.
- Symlinks, submodules, arbitrary live side effects and automatic reconstruction
  of a missing historical environment are not supported by the default profile.
  There is no universal semantic oracle or automatic restoration of old studies.

This implements an end-to-end **public framework**, not a claim that every
historical research backend or task has been ported or certified.

## Develop

```sh
python -m pip install -e ".[dev,mcp]"
python -m unittest discover -s tests -v
ruff check .
python -m build
```

The default tests use synthetic inputs and mock native transport where noted.
Actual Docker integration tests are opt-in; see [validation](docs/validation.md).
No model endpoint is contacted by the bundled tests.

An [inactive GitHub Actions template](examples/ci.github-actions.yml) is included.
An authorized maintainer can install it as `.github/workflows/ci.yml` to enable
the cross-platform and native Docker jobs. This initial publication does not
claim that GitHub-hosted checks have run.

MIT license. See [NOTICE](NOTICE) for provenance and distribution boundaries.

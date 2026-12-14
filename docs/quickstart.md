# From a session to a scored run

[Install SWE-SessionSift](../README.md#quickstart) and work in a private directory. Only the host should have access to the original export, evidence, reviews and study ledger. Use the same checkout for calibration and scoring. The evaluator records a digest of the Python implementation.

For automated construction, start with [session recovery](recovery.md). Pass each returned draft to step 3. Steps 1 and 2 describe manual construction.

## 1. Identify a request

Supply a UTF-8 JSON file named `source.json` with a top-level `source` object. Use a session export you have permission to process.

| Field under `source` | Value |
| --- | --- |
| `id` | Unique session ID |
| `kind` | `user_provided` |
| `provenance` | Origin of the session and authorization for this use |
| `messages` | Ordered array of messages, each with `id`, `role`, `origin` and `text` |

Use `user`, `assistant`, `tool`, `system` or `developer` for the role. Set origin to `human`, `agent` or `unknown` according to the export. For nested exports, provide a [field mapping](protocol.md#1-normalize) or a [Python adapter](extensions.md#source-adapter).

```sh
swe-sessionsift normalize --input source.json --output session.json
swe-sessionsift anchors --input session.json
```

Read the messages in order. A user message can refine an earlier request, correct it or start a new task. Choose one goal a reviewer can assess independently. Only requests with a human origin can define that goal.

## 2. Prepare the case

Run `swe-sessionsift contract` or ask the curator to call `describe_contract`. Use the [proposal fields](protocol.md#2-recover-a-draft) to author two private files.

- `proposal.json` holds the proposal object. Quote the selected requests, specify their release order and connect every requirement and acceptance claim to a criterion.
- `evidence.json` holds an array of evidence records. Cite the exact lines of the code, specification or observation that supports each fact.

For an Analytical task, choose `delivery.kind = "answer"` and leave `allowed_paths` empty. For a Modification task, choose `"files"` and list the permitted edit paths. Choose the evaluator by the evidence needed to decide success.

| Evidence | Evaluator ID | Configuration |
| --- | --- | --- |
| Exact values in a JSON answer | `builtin/json-fields-v1` | `checks` maps each criterion ID to `field` and `equals`. |
| File contents or mode | `builtin/files-v1` | Each entry in `checks` has `path`, `operation` and `value`. |
| Tests or executable behavior | `builtin/native-v1` or `builtin/python-behavior-v1` | Pin a local image, timeout and checks. [Native setup](agents.md#candidate-mcp) |
| Claims requiring interpretation | `builtin/two-judges-v1` | Register a [host evaluator](extensions.md#two-model-judges) with two independent adapters. |

For a single-turn case, justify each later request you can safely give upfront. For a multi-turn case, supply one release for each selected request. Set [conditional triggers](recovery.md#conditional-release) for information that depends on a request or observation. Without a policy, releases follow the submitted replies in order.

Run the following Python blocks in order in the same host process. The first turns the reviewed inputs into a private draft.

```python
from pathlib import Path

from swe_sessionsift.contracts import canonical, loads
from swe_sessionsift.recovery import prepare


def read(name):
    return loads(Path(name).read_bytes())


def save(name, value):
    with Path(name).open("xb") as stream:
        stream.write(canonical(value))


draft = prepare(read("session.json"), read("proposal.json"), read("evidence.json"))
save("draft.json", draft)
```

## 3. Calibrate and qualify

Create `controls.json` with the [required controls](protocol.md#3-calibrate). Include a correct answer, a valid alternative, an unchanged submission, an omission, an incorrect answer and the missing-evidence control. The Python behavior evaluator requires three additional negative controls.

```python
from swe_sessionsift.plugins import evaluator
from swe_sessionsift.qualification import calibrate, review_packet
from swe_sessionsift.store import Store

checker = evaluator(draft["body"]["evaluator"]["id"])
checker.store = Store(Path("calibration-study"))
certificate = calibrate(draft, read("controls.json"), checker)
save("calibration.json", certificate)
if certificate["body"]["status"] != "passed":
    raise RuntimeError("Inspect the retained control results in calibration.json")
save("packet.json", review_packet(draft, certificate))
```

Give `packet.json` to two independent reviewers. Keep their signed-off [review records](protocol.md#4-review-and-qualify) in a JSON array named `reviews.json`. The host verifies reviewer identity. These reviews concern the case design and are separate from grading an agent response.

```python
from swe_sessionsift.qualification import qualify

case = qualify(draft, certificate, read("reviews.json"))
save("case.json", case)
```

Keep `case.json` private. It includes the controls, acceptance evidence and reviews.

## 4. Run and audit

Choose **one** route per case and study. Opening a task consumes its attempt.

- **MCP client.** Start a [candidate server](agents.md#candidate-mcp) in a separate client with only candidate tools enabled. After the final submission, [score on the host](agents.md#score-from-the-host).
- **Python harness.** Register a [harness](extensions.md#candidate-harness) and run the commands below. Set `HARNESS` to its installed entry point and `EVALUATOR` to the evaluator selected at calibration.

```sh
swe-sessionsift plugins
swe-sessionsift run --case case.json --study run-study \
  --harness "$HARNESS" --evaluator "$EVALUATOR"
```

Set `RUN_ID` to the returned `run_id`, then check the stored score.

```sh
swe-sessionsift audit --study run-study --run-id "$RUN_ID"
```

A successful audit returns `score_verified`. A solved task requires every applicable criterion to pass. Report `UNSOLVED`, `NOT_EVALUABLE` and `INFRA_ERROR` separately. See [exit codes](protocol.md#exit-codes-and-reporting) for automation.

# Recover tasks from a session

Run recovery on the trusted host. The output contains private evidence, source
IDs and unreleased messages. Give the candidate only its current public view.

## Local recovery

```sh
swe-sessionsift recover --input private/recovery.json --output private/drafts.json
```

The Python equivalent is `from swe_sessionsift.construction import recover`,
followed by `recover(data)`. The curator MCP tool is `recover_tasks(data)`.
All three use the same offline constructor. They make no network or model calls.

Use the [source and evidence formats](protocol.md#1-normalize). The following
table lists the top-level fields of the private input.

| Field | Meaning |
| --- | --- |
| `source` or `session` | One authorized export or its normalized envelope |
| `author` | Curator identity |
| `clearance` | Host-reviewed `rights_basis`, `public_inputs_reviewed` and `private_evidence_reviewed` |
| `inputs` | Optional map from human request IDs to public file snapshots for that stage |
| `evidence` | Independent documents, code or runtime records for factual claims |
| `policies` | Optional map from initial request IDs to [release policies](#conditional-release) |
| `native` | Optional map from initial request IDs to host-approved test plans |
| `upfront` | Optional map from initial request IDs to safe disclosure reasons for every later request |

Each entry in `tasks` carries a family ID, source request IDs and a requirement
ledger with exact quotes, user turns and proposed requirement types. A
`draft` can enter [calibration and review](quickstart.md#3-calibrate-and-qualify).
A `hold` includes the unresolved reason. The CLI writes the report and returns
exit code 3 if any goal is on hold. Invalid inputs fail with code 2.

The offline constructor uses English follow-up cues, assistant questions
and host policies to group requests. An explicit new task starts a new group.
Quoted file contents retain internal punctuation. If a user answers “Which
message ID?” with “43”, the criterion connects the original question and
the clarification. A mandatory `correct` transition can replace an earlier
ID of the same type. Earlier constraints remain separate checks. Both source
quotes keep their original turns. Review ambiguous corrections before use.

- **Analytical tasks.** Match explicitly named paths and typed IDs before
  ranking lines by shared terms. For message delivery, processing and job
  outcomes, check the recorded state and flag conflicting reports. A unique
  trace or correlation ID can link two observations. Both lines appear in the
  claim's citations. A schedule alone cannot establish completion. Missing,
  tied or conflicting matches put the goal on hold. Reviewers check that
  the selected evidence answers the question.
- **Modification tasks.** Explicit requests such as `Set PATH to exactly "VALUE".`
  generate equality checks. `Keep PATH unchanged.` uses the supplied baseline.
  For behavioral tasks, bind a reviewed test plan under `native[initial_id]`.
  Supply `allowed_paths`, an immutable `image`, `timeout`, `evaluator_files`
  and `tests` keyed by ledger requirement ID. Each test uses the native
  evaluator's `argv`, `pass_codes` and `fail_codes`. Recovery never executes
  historical commands. Without an applicable check, the goal stays on hold.

## Conditional release

For manually prepared tasks put the policy under `proposal.interaction.policy`
and set the interaction mode to `multi_turn`. For automatic recovery put it
under `policies[initial_id]`. The keys below refer to later human messages
in the original session. Replace them with the corresponding event IDs.

```json
{
  "max_turns": 6,
  "transitions": {
    "u2": {
      "after": ["u1"],
      "when": [{"request": "Which message?"}, {"request": "What is the message ID?"}],
      "effect": "inform",
      "required": true
    },
    "u3": {
      "after": ["u2"],
      "when": [{"request": "May I apply the change?", "signal": "review_complete"}],
      "effect": "approve",
      "required": true
    }
  },
  "edit_after": ["u3"]
}
```

A new run exposes the first request. Each reply evaluates the eligible
transitions against the preceding state. Entries in `when` are alternatives.
Fields within an entry must all match. Literal requests take priority,
ignoring case, whitespace differences and trailing question marks, periods
or exclamation marks.

New policies default to `"matching": "intent-v1"`. For an `inform` transition,
a limited set of English questions can match one unambiguous request.
For example, “Could you share the next file?” matches “Next file?”.
Prerequisites and host signals still apply. Approvals, refusals and
corrections require explicit triggers. Set `"matching": "literal"` to use
only the listed phrases. Older frozen policies without this field replay
with literal matching.

A trusted host can record `run.observe({"kind": "policy_signal", "name": "review_complete"})`.
An `exit_code` condition matches an observed native command. Signals and exit
codes apply only to the current turn. Candidate text cannot create host events.

Several transitions can fire together in source order. Each releases its
original message and files once. A decline takes precedence and cannot
release files. Use `correct` with an observed error condition. For edits
requiring authorization, list the mandatory approval IDs under `edit_after`.
The framework checks the file snapshot against the approved scope. Keep
external systems isolated throughout the run.

Without a match the user gives a neutral reply and releases no new material.
A candidate can set `final: true` in a conditional submission or pass
`final=true` to MCP `submit`. The last allowed turn always closes the run,
as does the reply following the last release. Missing required stages prevent
completion even if the final answer is correct. Every captured transition
is replayed during audit. The standalone `project` command replays text only.

When recovery sees an assistant question followed by a human clarification,
it can propose an exact request trigger. Review the trigger and alternatives.
Supply an explicit policy for approvals, refusals and corrections. Existing
manually prepared multi-turn tasks without a policy use sequential delivery.

## Paired views

For a task whose later information was independently available at the start,
set `upfront[initial_id]` to a map of later request IDs to reviewed reasons.
Only mandatory, request-triggered `inform` stages qualify. Recovery returns
`draft` and `upfront_draft` under one family ID. Their interaction schedules
differ. Their requirements, claims, inputs and checks remain the same.
Calibrate and review each draft separately.

## Model-assisted construction

For more complex goals, pass an authorized Python callable as
`recover(data, constructor=propose)` or register it in the
`swe_sessionsift.constructors` entry point group. Select it explicitly with
`swe-sessionsift recover --constructor NAME --input private/recovery.json`.

The callable receives a private JSON object containing `instruction`, `session`,
`evidence` and `contract`. It returns a list of proposals using the contract's
fields except `author`, `clearance` and `releases`, which the host binds.
Account for every human request exactly once. Use a policy for multi-turn
proposals. Generated proposals can select the file, JSON or two-judge evaluator.
Native tests and host policies belong to the local construction path.
Pin the provider, model, prompt and adapter version in the study record.
Use a provider approved for the supplied material. Review all generated
proposals before qualification.

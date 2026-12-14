# Public protocol v1

See the [host walkthrough](quickstart.md) for a complete sequence. All inputs are UTF-8 JSON. Duplicate keys, non-finite
numbers, unknown required enums and inconsistent bindings fail explicitly.

## Records and authority

Sessions, drafts, calibrations, cases and grades are envelopes:

```json
{"schema": "sessionsift/draft/v1", "id": "SHA256", "body": {}}
```

The ID hashes the schema and canonical JSON body. These are drift checks, not
signatures. A malicious host can invent source material; the framework cannot
establish external authenticity from JSON alone.

The trusted host owns private storage, source-rights checks, reviewer identity,
installed extensions, model authorization and resource policy. Candidate-facing
tools are a different capability surface. Neither the candidate nor its source
text may configure host imports, credentials, mounts or graders.

## 1. Normalize

Input envelope: `{"source": SOURCE}`. A source has:

- `id`: source-native session identity;
- `kind`: `user_provided` for session exports;
- `provenance`: host-supplied origin/rights description;
- `messages`: ordered `{id, role, text, origin}` records.

Roles are `user`, `assistant`, `tool`, `system`, `developer`. Origins are
`human`, `agent`, `unknown`. Empty captured tool text is allowed; an absent
text field is not fabricated as a successful empty output.

Use an explicit `layout` for native nested JSON. It contains paths for
`session_id`, `events`, `event_id`, `role`, `text`; a `roles` map; `kind` and
`provenance`; optionally `origin` and `origins`. Unmapped roles are errors.
An absent origin map produces `unknown`, not a guessed human identity.
Only the declared fields are projected; post-hoc summaries are not copied.

Pass the output of `normalize` directly to `anchors` or wrap it in
`{"session": SESSION}`. The command lists user events and their human
attribution. The curator selects a goal and justifies the release schedule.

## 2. Recover a draft

Use [recover](recovery.md) for automated construction or `prepare` for a reviewed proposal.

Input envelope: `{"session": SESSION, "proposal": PROPOSAL, "evidence": [...]}`.
Inspect field names and allowed values with `swe-sessionsift contract`.

| Proposal field | Contract |
| --- | --- |
| `author` | Host-declared curator identity |
| `request_ids` | Distinct human-attested user IDs in exact source order |
| `boundary` | Three true predicates: independent delivery, dependency reduction, independent verdict; substantive rationale |
| `interaction` | `mode`, rationale and `advance_safe` reasons keyed by each later upfront request |
| `requirements` | Unique ID, selected `request_id`, exact original `quote`, requirement text |
| `claims` | Unique ID, kind `fact` / `target` / `uncertain`, statement and evidence citations |
| `criteria` | Unique ID, nonempty requirement and claim references, explicit pass/fail/unknown rules |
| `releases` | One `{request_id, files}` per selected request, in order |
| `delivery` | Kind `answer` or `files`; explicit allowed relative-path patterns for file changes |
| `evaluator` | Frozen evaluator ID and private configuration |
| `clearance` | Rights basis and affirmative host review of public inputs and private evidence |

Each evidence item has `{id, kind, text, provenance}`. Kinds are `document`,
`repository`, `observation`. Its exact UTF-8 hash is retained. Selected requests
also receive `event:ID` source references, but a request cannot prove an
existing factual state. Historical assistant answers are not admitted as an
independent source kind.

Citations have `{source, start, end, quote}`. Bounds are inclusive, one-based
logical lines. The quote must occur inside that exact slice; the complete
source byte hash is separately bound. Every selected request must have a
requirement. Every requirement and every acceptance claim must appear in at least one criterion.

For `single_turn`, all selected requests are released together, with explicit
advance-safe reasons for later requests. For `multi_turn`, optional `interaction.policy` controls
[conditional releases](recovery.md#conditional-release). Without a policy each reply advances one step.
No freeform rewritten Query replaces the original request text in this profile.
Anonymization must happen in a separately reviewed source projection first.

Files use portable relative names and:

```json
{"encoding": "utf-8", "content": "text\n", "executable": false}
```

Binary files use canonical `base64`. No symlinks, submodules, reparse points,
external hardlinks, path traversal, Windows device names, case-colliding
directory components, or file/directory collisions are accepted. Limits:
8 MiB per file, 64 MiB per snapshot, 10,000 files. These cause explicit holds,
not partial snapshots. Future input releases cannot overwrite earlier files.

`snapshot --git-dir ... --revision FULL_COMMIT_ID` reads actual local commit,
tree and blob bytes with lazy fetching disabled. It performs no checkout,
hooks, network fetch or product execution. Dirty working trees and absent
historical objects require a separate source adapter.

## 3. Calibrate

Input envelope: `{"draft": DRAFT, "controls": CONTROLS}`.
Select the installed evaluator explicitly with `--evaluator`.
For model Judges, also provide a durable `--study`.

All profiles require the following six controls. The Python behavior profile adds three more.

| Name | Expected outcome | Additional binding |
| --- | --- | --- |
| `positive` | SOLVED | Source-grounded reference |
| `equivalent` | SOLVED | Distinct, legitimately equivalent submission |
| `no_op` | UNSOLVED | Empty answer and actual unchanged full input snapshot |
| `omission` | UNSOLVED | Declared intended criterion must be violated |
| `wrong` | UNSOLVED | Declared intended criterion must be violated |
| `missing_evidence` | NOT_EVALUABLE | Identical positive submission; the host actually withholds evaluator sources |

A control is `{submission: {answer, files}, target}`. `target` is a criterion
ID for omission/wrong controls, otherwise null. Candidate-authored labels do
not change the evaluator condition. Infrastructure exceptions are tested
separately; an exception is never a passing negative task control.

Failed calibration returns a retained `rejected` record and CLI exit 3.
Changing the expected answer to fit an observed result is not verification.
Controls run in the declared order and stop on the first failure. Infrastructure
failure has status `blocked_infrastructure`, not an incorrect reference answer.
Later controls retain their supplied fixture with `grade: null`; no later
Judge roles are dispatched. A stopped certificate cannot qualify.

The `builtin/python-behavior-v1` profile additionally requires `early_exit`,
`hard_exit` and `spoofed_result` controls, each targeting a real criterion and
expecting UNSOLVED. This is a prospective profile, not an upgrade of historical
six-control admissions.

## 4. Review and qualify

`review-packet` binds the complete draft, control submissions, judgments and
calibration, not just opaque answer hashes.

Two reviews must each contain `reviewer`, `kind`, `input_id`, `decision`,
`checks`, `requirements`, `reason`. Reviewer identities differ from the author
and one another. For user-provided sessions, set `kind` to `host_attestation`.
Each reviewer binds the packet's `input_id`, marks each name in `required_checks`
and each requirement ID in the respective `checks` and `requirements` maps, and
records a reason. Qualification requires two `approve` decisions with every
entry set to true.

The host must authenticate and separate actors. Names, hashes and an `approve`
string do not prove independent human or model review. The curator MCP cannot
call qualification or mint approval records.

`qualify` verifies saved results without resampling model opinions. Deterministic
controls are replayed offline; two-Judge response citations and aggregation
are revalidated from their retained replies. A qualified case retains its
complete version-bound construction and review records.

## 5. Deliver and capture

`project` is a trusted-host operation. A candidate MCP server additionally
enforces turn progression so the candidate cannot select a future turn.

A submission is `{answer: string, files: FULL_SNAPSHOT}`. Answer-only tasks
still preserve their supplied file snapshot. A file task delivers actual
contents, not an unvalidated patch string or a promise to edit later.

Candidates receive original requests, public delivery scope and current file
inventory. They do not receive source-native identities, hidden criteria,
reference answers, reviews or evaluator files. Host plugins are trusted code;
MCP candidate tools and Docker mounts enforce the candidate-facing boundary.

Construction of a run object and MCP discovery do not claim a Case. Activation
claims it immediately before first public task access and starts the time budget.
After activation, failure/disconnection preserves the consumed allowance.
Per-turn input/reply records, tool observations, final submission
and capture manifest are immutable. The committed SQLite capture ID binds the
manifest. Capture-only audit checks the exact turn chain and file-release timeline.

Each Docker command starts a fresh, offline container. Files persist via the
captured snapshot; background processes and temporary container state do not.
Install dependencies in the pinned image. Do not assume package installation,
deployment or arbitrary live side effects are available.
Native candidate execution stages an owned `/workspace/source` directory on
a disposable Docker volume. A checked input archive preserves primary bytes and
executable modes; the output archive is decoded without extracting arbitrary
members onto the host. Symlinks/hardlinks/sparse/special entries are rejected.
Direct Windows filesystem capture cannot attest POSIX modes and fails explicitly.

## 6. Evaluate

Scoring claims the **run ID**, not the answer hash. A changed answer cannot
open another grading slot. The calibrated implementation and Judge versions
must match before any grading claim or model dispatch.

Built-in evaluators:

- `builtin/json-fields-v1`: explicit JSON-field equality; not a semantic oracle.
- `builtin/files-v1`: literal equals/contains/absent/hash assertions for declared
  artifact contracts; not proof of arbitrary program behavior.
- `builtin/native-v1`: separate hidden evaluator files and actual pinned-image
  commands with disjoint, declared pass/fail exit codes. Unexpected exit codes,
  unavailable runtimes, OOM and timeouts are infrastructure failures.
- `builtin/python-behavior-v1`: the host freezes call inputs/expected values and
  compares captured native return data outside the submitted-code process.
  Expected values and host predicates are not mounted into that process.
  Early exit, absent/malformed return data and wrong values are task failures;
  runtime failures remain distinct. This observed-call profile is not a proof
  of arbitrary Python program correctness or of every possible adversarial behavior.
- `builtin/two-judges-v1`: provided through a configured Python evaluator
  factory. Each role receives one atomic claim at a time. Both positive and
  negative decisions require [authorized citations](extensions.md#two-model-judges).

Model Judge calls require a durable role ledger. Each response is written before
semantic validation. Captured roles replay their original response; failed or
ambiguous slots refuse another call. If role B fails after role A completed,
role A's response remains separately retained. Captured invalid JSON-shaped
records are consumed responses, not provider outages.

Agreement produces a criterion decision. Disagreement is `not_decidable`, not
an individual Judge claiming that source evidence is missing. A jointly
violated criterion means UNSOLVED; otherwise undecided means NOT_EVALUABLE;
all satisfied means SOLVED. Public edit-scope violations also mean UNSOLVED.

The final score is committed with a digest in a separate `score_bindings` table.
Default `audit` checks that anchor plus case/run/capture/assurance, grade input,
observations and aggregate outcome. Model-mode grades are also checked against
the retained original role requests/responses. No Judge or task code is rerun.
Use `audit --capture-only` for a trajectory without score certification.
Legacy completed scores without an original anchor remain uncertified; creating
the new sidecar table never backfills an approval or refunds an allowance.

## Exit codes and reporting

| Exit | Meaning |
| --- | --- |
| 0 | Command completed; inspect its explicit stage/status/outcome |
| 2 | Invalid input, consumed allowance, unsupported operation or operational failure |
| 3 | Retained failed calibration or privacy hold |
| 4 | Completed evaluation yielded NOT_EVALUABLE or INFRA_ERROR |

A legitimate UNSOLVED evaluation is a completed evaluation, not a CLI failure.
Reserved, exposed, captured, interrupted, protocol-error and infrastructure-error
run states are separate. Never infer model calls from a reservation count or
count a replay as a new model run.

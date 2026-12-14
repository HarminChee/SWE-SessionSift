# Agent contract

## Interfaces

Read `swe-sessionsift contract` for field descriptions. Construction stages take JSON via stdin or `--input`. Use `--output`
for a new immutable JSON file. Never parse a nonzero command as a passed gate.

| Command | Required JSON fields |
| --- | --- |
| `normalize` | `source`; optional explicit `layout` |
| `anchors` | Direct output of `normalize` or an object with `session` |
| `recover` | `source` or `session`, `author`, `clearance` and approved inputs or evidence. A hold returns exit 3. |
| `prepare` | `session`, `proposal`, `evidence` |
| `calibrate --evaluator ID` | `draft`, `controls` |
| `review-packet` | `draft`, `calibration` |
| `qualify` | `draft`, `calibration`, `reviews` |
| `project` | `case`; optional `turn`, `replies` |

`collect`, `run`, `score`, `audit` and `status` use an explicit private
`--study`. Candidate and grading allowances are durable per case/run in that
study, including after errors. A different study is a different experiment,
not a recovery of the old attempt.
MCP initialization/listing alone creates no Case claim or active time budget.
Once public task access activates the run, disconnects remain consumed attempts.
`audit` verifies the bound final score without model calls; `--capture-only`
does not certify a score. Legacy scores lacking an original score digest remain
uncertified instead of receiving a newly inferred approval.

## Evidence

Sources have a unique ID, kind, complete text and provenance. Citations name a
source, inclusive one-based `start`/`end` lines, and a literal `quote` inside
those lines. Factual claims cannot use the request as proof of existing state.
Every requirement binds an original selected user quote and every criterion
covers requirements and independently supported claims. Every requirement and every claim must appear in at least one criterion.

File snapshots use relative paths and `{encoding, content, executable}` objects.
Encoding is `utf-8` or canonical `base64`. Symlinks, submodules, reparse points,
hardlinks, traversal and ambiguous cross-platform names are not supported.
Per-file and total snapshot limits are explicit failures, never truncations.

## Assurance

Two distinct reviewer names are host attestations, not authenticated identities
by themselves. The host must authenticate and separate actors and provide all
review evidence. The declared controls verify supplied conditions, not all
possible answers. The Python behavior profile adds early-exit, hard-exit and
spoofed stdout negatives to the six basic conditions. Privacy pattern checks
are not anonymization or publication clearance.

The native backend uses local digest-pinned images, no network, a non-root
user, a read-only root, resource limits and only declared mounts. Command
containers are fresh; file snapshots persist, background processes do not.
Candidate commands run in `/workspace/source` on a newly owned native volume.
Docker's archive stream supplies file bytes and executable modes together;
Windows host metadata or remembered input modes are not substitutes.
Install dependencies in the pinned image before running a task.

The Candidate must have a fresh model context and a host-enforced tool allowlist.
Do not give it curator/reviewer context, general host filesystem/search, terminal
or unrelated MCP tools. Exclude private editors, attachments, memory and automatic
context. Keep private case/study storage outside its visible environment.
MCP isolates only its own capability surface, not a separately privileged client.

Full protocol and integration documentation:
https://github.com/HarminChee/SWE-SessionSift/tree/main/docs

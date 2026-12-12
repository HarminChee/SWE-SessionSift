# Agent contract

## Interfaces

The CLI accepts one JSON object per stage via stdin or `--input`. Use `--output`
for a new immutable JSON file. Never parse a nonzero command as a passed gate.

| Command | Required JSON fields |
| --- | --- |
| `normalize` | `source`; optional explicit `layout` |
| `anchors` | `session` |
| `prepare` | `session`, `proposal`, `evidence` |
| `calibrate --evaluator ID` | `draft`, `controls` |
| `review-packet` | `draft`, `calibration` |
| `qualify` | `draft`, `calibration`, `reviews` |
| `project` | `case`; optional `turn`, `replies` |

`collect`, `run`, `score`, `audit` and `status` use an explicit private
`--study`. Candidate and grading allowances are durable per case/run in that
study, including after errors. A different study is a different experiment,
not a recovery of the old attempt.

## Evidence

Sources have a unique ID, kind, complete text and provenance. Citations name a
source, inclusive one-based `start`/`end` lines, and a literal `quote` inside
those lines. Factual claims cannot use the request as proof of existing state.
Every requirement binds an original selected user quote and every criterion
covers requirements and independently supported claims.

File snapshots use relative paths and `{encoding, content, executable}` objects.
Encoding is `utf-8` or canonical `base64`. Symlinks, submodules, reparse points,
hardlinks, traversal and ambiguous cross-platform names are not supported.
Per-file and total snapshot limits are explicit failures, never truncations.

## Assurance

Two distinct reviewer names are host attestations, not authenticated identities
by themselves. The host must authenticate and separate actors and provide all
review evidence. Six controls verify those supplied conditions, not all possible
answers. Privacy pattern checks are not anonymization or publication clearance.

The native backend uses local digest-pinned images, no network, a non-root
user, a read-only root, resource limits and only declared mounts. Command
containers are fresh; file snapshots persist, background processes do not.
Install dependencies in the pinned image before running a task.

Full protocol and integration documentation:
https://github.com/HarminChee/SWE-SessionSift/tree/main/docs

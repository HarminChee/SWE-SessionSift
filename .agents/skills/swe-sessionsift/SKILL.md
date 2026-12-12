---
name: swe-sessionsift
description: 'Recover source-bound software tasks from conversations, calibrate evaluators, and run or audit agent evaluations with SWE-SessionSift. Use for session-to-task construction, evidence and requirement checks, text or repository-file tasks, staged interactions, MCP integration, and one-shot evaluation.'
---

# SWE-SessionSift

Use the same installed Python core through the CLI or MCP. Never substitute a
plausible task, a historical assistant answer, or a successful-looking receipt
for the original request and independently grounded acceptance criteria.

## First use

1. Run `swe-sessionsift --version` and `swe-sessionsift doctor`.
2. For a zero-model walkthrough, run
   `swe-sessionsift demo --profile files --output demo-output`.
   Use a fresh output directory. This is synthetic, not a real model evaluation.
3. Read [the contract](./references/contract.md) before processing real data.

## Recover and qualify a task

1. Obtain the host's data-rights and exposure authorization. Keep real sessions,
   drafts, controls, reviews and run artifacts in private, untracked storage.
2. Normalize complete selected text and explicit roles. Unknown or agent-origin
   user containers are not human instructions. Anchors are not automatic tasks.
3. Select one independently deliverable goal. Preserve original requests,
   corrections, requirement coverage and the justified interaction order.
4. Use `prepare` or the curator MCP `prepare_task` tool with independent evidence,
   exact citations, typed claims, public files, delivery scope and evaluator.
   Resolve holds from source; do not silently drop requirements.
5. Run `calibrate` with positive, equivalent, no-op, omission, wrong-answer and
   missing-evidence controls. A rejected calibration is retained, not qualified.
6. Give the complete `review-packet` to two separate host-authenticated reviewers.
   Do not write your own approvals or call synthetic attestations real reviews.
7. The trusted host runs `qualify`. The curator MCP intentionally cannot approve,
   qualify, execute a candidate, or read arbitrary host files.

## Run and evaluate

1. Pin the package, evaluator, Judge adapters and any Docker image. Do not edit a
   qualified case in place or change the evaluator after seeing the answer.
2. Give the candidate a separate MCP server with `--role candidate`, the frozen
   case and a fresh study ledger. Never attach curator tools to that candidate.
3. Candidate tools reveal only released requests and files. Use `submit` to
   advance an actual staged interaction. Do not request future turns directly.
4. `run_command` exists only when the host explicitly selects an immutable Docker
   image. Task code must not execute on the shared host. Do not enable network,
   mount hidden evaluators, or relax isolation to get a passing result.
5. Capture first, then let the trusted host run `score` and `audit`. The candidate
   cannot grade itself. Use stable run IDs, not answer hashes, as grading slots.
6. Respect consumed reservations, failed captures and claimed grading slots.
   No automatic candidate retry, Judge resampling or best-of-N selection.

## Report accurately

Separate SOLVED, UNSOLVED, NOT_EVALUABLE and INFRA_ERROR. A reservation is not
proof that a model ran; a hash is not source authenticity or review independence.
Disclose replay/synthetic harnesses, unsupported source formats and missing
native prerequisites. Do not upload private examples with the framework.

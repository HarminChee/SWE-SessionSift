# Streetlight reporting service — clarified-input profile

This is a private preparation package pending its parent's independent release
decision. It is not a new human task, an initial-only historical replay, an R5
qualification, an R6 result or an independent source-review approval.

## Deliverable and roles

Implement the complete supplied user requests in a root `server.js`, run by
Node, with no reference/evaluator access. `prepare` starts an empty writable
workspace. Give the task text to the solver separately; references, controls
and hidden checks remain evaluator-only. The reference is a new standard-library
HTTP service, not an assertion that the historical assistant solution was correct.
Candidate-provided tests never substitute for the hidden evaluator.

## Source-faithful acceptance

All twelve complete user messages are supplied. In particular, the later
`reports`-key correction overrides the earlier naked-array wording. Reports
contain the named request fields, an ID and status. The evaluator checks real
create, list, detail, filter, resolve and reopen requests, validation, calendar
and timezone handling, 404/405/415 behavior, Allow sets and Location headers.
It executes the real entrypoint twice, observes the actual process and Linux
listening sockets, and requires 127.0.0.1 with PORT or default 3000.

The source does not prescribe a numeric location-length cap, exact success
status numbers, general validation-error status numbers or error wording.
Successful JSON results may use a suitable 2xx code; unspecified validation
failures may use a 4xx code with the required error string. The explicitly
requested 404/405/415 codes remain exact. An individual report may be returned
directly or in a single-key wrapper: the source never names that outer wrapper.
The later list, health and error shapes are explicit and are checked exactly.
No key/property order, JSON indentation/newline, HTTP header capitalization,
private module exports or candidate-authored test names are imposed.
Allow header ordering and separator whitespace are semantically equivalent.
There is no invented authentication, UI, deployment, storage, npm, extra CLI,
example-output file or live municipal integration requirement.

## Reproduction

Use the exact SDK/evaluator binding in package.json and the official Node
22.23.3 Linux/amd64 digest in the runtime profile. No third-party dependencies
are needed; no dependency installation or registry access occurs during checks.
Invoke `python -m swe_sessionsift.dataset_packages verify PACKAGE`,
`prepare PACKAGE --workspace FRESH_WORKSPACE`, `check PACKAGE --workspace WORKSPACE`,
or `self-test PACKAGE --output NEW_RECEIPT.json`.
Use `--wsl-distro Ubuntu-24.04` for the designated Windows/WSL Docker backend.
Do not run service or evaluator code on a host.

The container is non-root, offline and read-only except the separately prepared
candidate workspace. During checking both submission and evaluator mounts are
read-only; the actual service runs as a child with the Node filesystem permission
restricted to the submission. The hidden runner captures actual HTTP replies,
stdout/stderr, socket and shutdown observations. Node's permission guard is a
tested additional boundary, not a general claim of perfect hostile-code security.
Finite controls are not proof against every possible adversarial submission.

The complete source, private identities, raw transcript bindings, old holds,
license-verification receipts and author/cold results are retained privately
outside this package. Attribution is in ATTRIBUTION.txt.

# Text encryption library

A self-contained new-file task with an empty starter workspace. Read
`public/task.txt`; do not provide the reference or evaluator to an agent.

The Node runtime is pinned in `package.json`. Obtain that exact image from
the official registry before checking a submission. Evaluation has no network.
No npm install or third-party package is required. Linux/amd64 is the validated profile.

From the repository root, use `python -m swe_sessionsift.dataset_packages`
with `verify`, `prepare --workspace FRESH_DIRECTORY`, `check --workspace
SUBMISSION_DIRECTORY`, or `self-test`, followed by this package directory.
The command layout and Windows/WSL option are documented in the dataset README.

Behavioral checks cover exact exports, independent keys, the payload format,
native AES-GCM interoperability, authentication, fresh nonces and dependency-free
loading. They are finite regression checks, not a proof against all malicious code.
A zero process exit alone is insufficient: every named check must return a decision.

This is a runnable curated package, not a claim of historical R5/R6 results or
the public framework's independent-review qualification. See `ATTRIBUTION.txt`.

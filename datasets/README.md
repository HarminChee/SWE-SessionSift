# Curated evaluation packages

This directory is separate from the framework's synthetic examples and from
private research archives. Only individually reviewed, rights-cleared packages
belong here. A question count, a directory or a successful hash check is not a
claim that a task is runnable.

Each package contains an anonymous ID, the complete selected request and inputs,
a substantive reference, a task-specific evaluator, controls, attribution and an
immutable runtime profile. Synthetic upstream requests are explicitly labeled;
they are not represented as requests from verified human users.
Package v3 also pins the actual framework and evaluator source bytes. Use the
repository revision accompanying the package; changing the implementation
requires an explicit new package validation, not editing an old expected hash.
Git preserves dataset file bytes without line-ending conversion. Do not
normalize a package's text after calibration: its hashes bind the exact bytes.
Original request text can contain meaningful Markdown line breaks, and
source-bound test projections preserve separator lines. Their scoped Git
whitespace rules do not alter the framework code's formatting checks.

## Prepare and check

Install this repository with Python 3.10 or newer:

```sh
python -m pip install -e .
```

Read the package's `runtime.image`, then explicitly obtain that exact digest
from its official registry. The framework never pulls an image implicitly.
For the Node 22 Linux/amd64 profile:

```sh
docker pull --platform linux/amd64 docker.io/library/node@sha256:bbf39cb344bb33c1f2eedb3b45b4a890eecfbac91a4f7bac020a95d4e4ea147e
```

For Python-only packages, the exact official Python 3.12.10 image is:

```sh
docker pull --platform linux/amd64 docker.io/library/python@sha256:97983fa8cc88343512862c62307159a82261c3528dc025f79e5a3f7af43e50b4
```

Some Node tasks use a Python test harness. Their official full Node image
contains Node 22.23.3 and Python 3.11.2, both checked through actual non-root
entrypoints:

```sh
docker pull --platform linux/amd64 docker.io/library/node@sha256:d05fa967fa1bbe6ba4fb48f9d4c55b5e6a8c8300aedb6b99a11c248a877d7bee
```

Select the image recorded in the individual package, not an arbitrary image
from this list. The harness language does not change the requested program
language. A Python-harness package can still require a Node.js deliverable.
Retained source clarifications remain explicit; these profiles do not claim
to replay the historical initial-only interaction.

Use an actual package directory in place of `PACKAGE`:

```sh
python -m swe_sessionsift.dataset_packages verify PACKAGE
python -m swe_sessionsift.dataset_packages prepare PACKAGE --workspace FRESH_WORKSPACE
python -m swe_sessionsift.dataset_packages check PACKAGE --workspace SUBMISSION_WORKSPACE
python -m swe_sessionsift.dataset_packages self-test PACKAGE --output NEW_RECEIPT.json
```

On Windows, add `--wsl-distro Ubuntu-24.04` to execution commands when Docker
is provided by that explicitly selected WSL distribution.

`prepare` creates a fresh workspace containing only public input files and
prints the actual request. Give those to the agent, not the package directory.
Do not mount reference answers, evaluator files or controls in the agent's
filesystem. `check` consumes the actual resulting file snapshot and runs the
evaluator through the framework's shared offline Docker backend. The host
remains responsible for isolating the agent client and its credentials.

`verify` checks only the exact file inventory and hashes. `self-test` actually
runs the reference, harmless whitespace and declared implementation equivalents, unchanged input and
task-specific incorrect submissions. A failed control stops the check and
returns a nonzero CLI exit. Infrastructure errors remain distinct from
incorrect submissions. Save execution receipts outside the immutable package.

## Boundaries

- Runtime dependencies must be pinned and available. Setup can require access
  to an official registry; evaluation itself has no network.
- Native checks are finite, explicit task-specific checks, not proofs against
  every possible malicious submission.
- These packages do not manufacture independent reviewer approvals or
  historical R5/R6 results. They are not automatically qualified-case envelopes
  under the framework's separate construction protocol.
- Repository MIT licensing does not relicense third-party data or references.
  Follow each package's attribution and license. Do not remove legally
  required upstream notices in the name of anonymization.
- Anonymous local IDs and removal of personal paths do not guarantee that
  distinctive public source content cannot be matched to its original source.
- Raw transcripts, native session IDs, private crosswalks, provider captures,
  private recovery receipts and internal product Cases are not distribution
  inputs.

The dataset package API lives in `src/swe_sessionsift/dataset_packages.py`.
It reuses the existing asset validation, Docker isolation, native evaluator
and outcome aggregation rather than introducing a host-shell fallback.

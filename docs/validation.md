# Validation

## Default suite

```sh
python -m pip install -e ".[dev,mcp]"
python -m unittest discover -s tests -v
ruff check .
python -m build
```

The suite checks exact source roles, chronology, coverage, citations, privacy
holds, calibration semantics, saved-opinion validation, reviewer bindings,
single-attempt concurrency, artifact/turn integrity, explicit failure states,
Git byte acquisition, packaged skill installation, CLI exit codes and real MCP
stdio exchanges. All source and replies are synthetic.

The default Docker transport tests are mocks: they verify command construction,
effective-profile validation and absence of host fallback. They do **not**
establish that a particular machine's Docker runtime is available or isolated.

## Opt-in actual Docker tests

Use a local immutable Python image. No test pulls an image or calls a model.

PowerShell:

```powershell
$env:SESSIONSIFT_TEST_IMAGE = 'sha256:YOUR_FULL_LOCAL_IMAGE_ID'
python -m unittest discover -s tests -v
```

POSIX shell:

```sh
SESSIONSIFT_TEST_IMAGE=sha256:YOUR_FULL_LOCAL_IMAGE_ID python -m unittest discover -s tests -v
```

For Docker inside a Windows WSL distribution, additionally set
`SESSIONSIFT_TEST_WSL` to its name.

The additional tests:

- execute as a non-root user, write public files and fail to read a real
  unmounted private fixture;
- verify cleanup of the exact owned container;
- run a native code task through actual positive/equivalent/negative controls
  and final evaluation;
- invoke native execution through the real candidate MCP tool and verify the
  captured file result.

These are synthetic framework checks, not formal dataset evaluations.

## Release checks

Build both sdist and wheel. Install the wheel into a new environment, outside the
source checkout, and run CLI demos, skill installation and the MCP client tests.
Inspect archive membership for accidental study data, credentials, host paths
or tests depending on a private workspace. Confirm `NOTICE` and the skill
reference are packaged.

The [source-only CI template](../examples/ci.github-actions.yml) is inactive.
An authorized maintainer can install it as `.github/workflows/ci.yml` using a
credential permitted to update workflows. Its matrix covers Windows/Linux,
Python 3.10/3.13, wheel installation and a separate actual native Docker job.
Do not call that template an executed CI result. CI itself is not proof of
data-rights clearance or of the correctness of every possible task oracle.

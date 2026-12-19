# Validation

[![Framework checks on main](https://github.com/HarminChee/SWE-SessionSift/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/HarminChee/SWE-SessionSift/actions/workflows/ci.yml)

## Default suite

Run these commands from a Git checkout. The test suite stays outside the installable package.

```sh
python -m pip install -e ".[dev,mcp]"
python -m unittest discover -s tests -v
ruff check .
ruff format --check .
python -m build
```

The suite checks exact source roles, chronology, coverage, citations, privacy
holds, calibration semantics, saved-opinion validation, reviewer bindings,
single-attempt concurrency, artifact/turn integrity, explicit failure states,
Git byte acquisition, packaged skill installation, CLI exit codes and real MCP
stdio exchanges.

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

## Release checks

Build both sdist and wheel. Install the wheel into a new environment, outside the
source checkout, and run `doctor`, `contract`, skill installation and the MCP client tests.
Inspect archive membership for accidental study data, credentials, host paths
or tests depending on a private workspace. Confirm `NOTICE` and the skill
reference are packaged.

## GitHub checks

The [workflow](../.github/workflows/ci.yml) runs on pull requests to
`main`, pushes to `main` and manual dispatch. It checks Python 3.10 and 3.13
on Linux and Windows. A separate Linux job runs Ruff, builds a wheel from
the source distribution and tests the installed wheel with Python 3.12.
It compares the installed skill with the checkout and pulls a Python image
for the Docker tests. Only the image ID is passed to the test suite.

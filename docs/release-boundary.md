# Release and data boundary

## One canonical public project

This repository is the public SWE-SessionSift framework. The former 0.1 SDK and
0.2 portable validation package are historical designs, not two parallel
current releases. The public 0.3.0 core implements normalization, recovery,
qualification, candidate delivery, capture, native/semantic evaluation and
agent interfaces under one new contract.

Small primitives from the MIT SDK are reused with their license preserved.
Restricted research snapshots and their deployment-specific consumers are
not copied, relabelled, made public by removing a notice, or silently enabled.
This is an independently implemented public workflow, not an assertion that
every historical source adapter, private checker or study-specific backend
was ported.

## Included

- Reusable Python source, CLI and two separate MCP capability surfaces.
- An Agent Skill using that same implementation.
- Synthetic source/task/control/reviewer fixtures and complete local tests.
- Explicit supported profiles and extension contracts.
- Build metadata, an inactive CI template and onboarding documentation.

## Excluded

- Real transcripts, native session identifiers and personal source metadata.
- Private tasks, GT, reference solutions, checker fixtures or historical patches.
- Model responses, provider captures, experiment databases or authorization files.
- Credentials, local host paths, provider accounts and company service profiles.
- Existing repository history or archived research results.

The empty target repository is initialized with new source-only history.
Removing a local path does not by itself grant rights to publish derived code
or data. The repository license covers this release, not third-party inputs.

## Separately curated dataset packages

An individually cleared derivative may be distributed under `datasets` with
its own complete input, reference, evaluator, immutable runtime, attribution
and validation. This is not permission to copy a private archive or the
restricted research engine. Original source identities and recovery receipts
stay outside the repository. Internal product Cases are excluded.

The [dataset package interface](../datasets/README.md) reuses the framework's
asset and native-runtime components. Package checks do not invent independent
review records, qualify an old study, or assert historical model results.
Third-party licenses remain distinct from the framework's MIT license.

## Supported scope

The framework supports answer tasks and regular-file snapshots, including binary
assets and executable bits; explicit single-turn or sequential request release;
deterministic, native and adapter-backed semantic evaluation.

It does not automatically discover all independent goals in an arbitrary export,
recover a missing dirty working tree, authenticate a human's intent, prove that
evidence is complete, reproduce all historical environments, or create valid
ground truth without expert/source review.

Default Git snapshots reject symlinks and submodules rather than omit them.
Default containers cannot perform network deployment or persist background
services between commands. Custom host integrations need their own controls and
privacy/isolation evidence; do not weaken the built-in checks to force a task in.

## Publication practice

Keep study output outside version control. The default ignore rules are a
convenience, not a privacy certification. Inspect the full tracked file set and
Git history before publishing. Scan decoded JSON strings and packaged contents,
not only filenames. Never upload a whole research workspace because its code
subdirectory appears clean.

Synthetic demonstrations and local validation do not certify a real dataset,
authorize model spending, reopen paused studies, or turn an infrastructure hold
into a binary coding result.

# Working on SWE-SessionSift

- The public contract is implemented once under `src/swe_sessionsift`.
  CLI, MCP and the skill must not develop separate scoring or admission rules.
- Read `docs/protocol.md` and `docs/release-boundary.md` before changing gates.
- Preserve source requests, requirement coverage, evaluator pins and
  once-only role/run identities. Never make a failed control pass by changing
  its expected outcome after observing the answer.
- Candidate tools must not expose private cases, future input, reviewers,
  calibration material, host paths or evaluator code.
- Execute task code only through the explicit isolated backend. Do not add a
  host-shell fallback, automatic credential discovery or implicit model calls.
- Use synthetic tests. Keep real sessions, private studies and credentials
  out of commits and distributions.
- Run targeted tests for changes, then the complete local suite and package
  checks before a release. Distinguish mock tests from actual Docker evidence.
- Preserve human-owner commit attribution. Do not add AI co-author trailers.

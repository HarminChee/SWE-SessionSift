# Clarified synthetic visa-table CLI

This is a bounded source-derived software package, not visa-policy data.
Its current version-specific validation is recorded separately. Existence or
byte closure alone does not imply runtime, formal R5/R6, or human approval.

The source contains the complete initial request and seven distinct subsequent
simulated-user clarifications. A new `visa-cli.js` and UTF-8 `data/requirements.json`
are outputs; the starter is empty. The two explicitly requested trip values and
the four India destinations are software requirements, not current visa policy.
Other rows may use different valid data. Never use this exercise for travel or
legal decisions. `reference/ASSET_USAGE.txt` explains table provenance.

The independent checker invokes the submitted CLI, never its tests or helpers.
It validates all table rows and a bounded twelve-row lookup sample of the actual
submission, then exercises a synthetic four-selector matrix, different data,
normalization, default/explicit JSON, two-line lookup text, sorted unique lists,
null/zero limits, no-match and empty-list behavior, help, malformed/unreadable and
invalid late-row tables, usage errors, streams and dependency-free execution.
The source does not require delivered tests; no test file/transport is invented.

JSON property order, indentation and additional metadata fields are accepted.
LF/CRLF are accepted. The exact India list spacing, help fragments, two explicit
row summaries, no-match advisory, `Duplicate option --origin` and `Invalid passport`
are sourced; arbitrary other error sentences and table-error exit values are not.
No closed country/passport/purpose catalogue is treated as official policy.
Duplicate four-key table rows have no imposed first/last winner; any matching
row is acceptable unless it contradicts the explicitly sourced trip correction.

Use the unchanged `swe_sessionsift.dataset_packages` verify, prepare, check and
self-test APIs/CLI. The manifest pins Node 22.23.3 Linux/amd64 and the exact SDK.
No image pull, network call or installation is part of evaluation. Windows uses
the existing WSL Ubuntu-24.04 backend. Only the instruction and input-role files
belong in a Candidate workspace; references and evaluator files stay hidden.

In the prospective isolated run, the independent evaluator owns exactly the named
shared-memory task directory `/dev/shm/visa-cli-work`; it copies primary bytes into
separate subjects there. It uses no `/tmp` or host temporary directory. Node's
filesystem permission view restricts each child to its own subject, without writes,
native addons, subprocesses or hidden-evaluator reads. Npm dependency trees are
not staged, NODE_PATH/PATH are empty, and the Node executable is invoked by its
absolute runtime path. Each CLI invocation has ten seconds, not a ten-second
budget for the whole suite. The declared outer bound is separate.

The three deliberately malformed JSON fixtures are exact indexed evaluator data,
not a global JSON/privacy exception. All raw bytes are still scanned. This bounded
software checker is not proof against every malicious implementation.

Use an explicitly owned runtime and fresh evaluation output roots. Native checks
and actual write/hidden-read probes verify only this declared software profile;
they do not grant model calls, historical result repair, travel-policy authority
or publication of unrelated data. Retained validation receipts identify the
exact package, source, controls and isolation scope rather than relying on a
directory name or a prior version's success.

# Clarified wristband assignment CLI

`public/task.txt` contains the complete initial request and all six distinct,
complete later source-user clarifications, supplied up front. The upstream user
is explicitly simulated. Later corrections govern the JSON container, start
range, exact duplicate rule, UTF-16 ordering and failure behavior. This is the
same inventory identity, not an additional task or a historical initial-only
replay. Older initial-only holds and results are not retroactively changed.

Create `wristband-assign.js` in the empty starter workspace and run
`node wristband-assign.js INPUT.json [--start N]` as requested. Input files used
by acceptance are synthetic evaluator data, not historical attendees. No private
helper, module export, product tests, extra file or installation is required.

Use `swe_sessionsift.dataset_packages` verify, prepare, check and self-test.
The manifest binds every payload, the exact SDK/evaluator, and the official
Node 22.23.3 Linux/amd64 image. On Windows use `--wsl-distro Ubuntu-24.04`.
Evaluation never pulls an image or installs dependencies. Only public inputs
and the printed task belong in the agent workspace; reference and evaluator
resources must remain hidden.

The bound checker runs the actual submitted CLI under non-root, offline,
read-only Docker isolation. Each invocation is additionally limited by Node
filesystem permissions to the submission and that invocation's exact input
file. It cannot read the host checker or other evaluator resources. Input
fixtures are read-only; neither product nor checker writes temporary files.
Candidate-provided tests are never substituted for host assertions.
The existing backend's unused tmpfs is not used by this package.

Checks cover per-type prefixes/counters, start zero/default/leading-zero values,
all four people per type across MAX_SAFE_INTEGER, minimum four digits, exact
output fields, lowercase UTF-16 ordering and stable ties, trimmed exact names,
case-distinct people, invalid containers/types/labels/duplicates, field-specific
errors, malformed/unreadable input, positional CLI syntax and clean stdout/stderr.
Checks impose a ten-second bound per CLI invocation, not a shared tiny batch
timer. The outer evaluator has its own declared bound.

JSON property order, indentation, single-line versus multiline layout and a
terminal newline are not requirements. Additional leading zeros are allowed
because the source says *at least* four digits. Error wording and line count are
not fixed beyond the requested prefix, nonempty message, relevant field/category,
streams and exit status. Array order is explicitly required and is NOT treated as
a harmless permutation. No precedence is imposed on multiply-invalid input,
and no additional validity policy for string-valued empty names is inferred.

This is a bounded automated package, not proof against every malicious program,
formal R5/R6 results, historical score repair, independent human approval, or
publication clearance.

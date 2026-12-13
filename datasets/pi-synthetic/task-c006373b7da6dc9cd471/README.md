# Clarified lightning-strike SVG generator

Read `public/task.txt`: the complete initial request and seven distinct same-goal
user clarifications are supplied together. The upstream user is simulated.
Implement the requested `strike-map.js` in the empty starter and invoke it as
`node strike-map.js input.json output.svg`. No historical helper, export,
acceptance-test file or external geographic asset is required.

The native package/v3 interface provides `verify`, `prepare`, `check`, and
`self-test` through `swe_sessionsift.dataset_packages`. `package.json` binds
every payload and the exact SDK. Only the instruction and input role are given
to a solver; the substantive reference and evaluator stay separate.

The immutable official Node 22.23.3 bookworm Linux/amd64 image also contains
Python 3.11.2. Python's standard XML parser examines actual output from the
actual Node CLI. No parser dependency is downloaded and task code never runs
on the host. On Windows, select `--wsl-distro Ubuntu-24.04`. Image acquisition
is explicit setup; evaluation uses the already installed image offline.

The runtime is non-root 65534, read-only, no-network and resource-bounded.
Each CLI call has its own ten-second limit. Native per-case files reside in
an explicitly owned, per-container shared-memory working directory. There is
no evaluator or product IO into `/tmp`. Node filesystem permissions allow only
the submission and that invocation's working files; evaluator reads are denied.
Candidate preparation separately verifies a writable owned workspace.

Checks preserve the exact formulas, half-up rounding, two-decimal geometry,
ordinary decimal intensity strings, numeric ranges, color boundaries, namespace,
direct input-ordered circles, exact title/count/legend and empty state.
Read/validation failures must preserve the existing output's bytes, identity
and mtime, and must not create an absent output. All execution streams and SVG
bytes are retained in the result. Malformed JSON fixtures are deliberate negative
data, stored as `.fixture` bytes and materialized as real input JSON files.

Attribute order, quote style, whitespace, XML namespace-prefix spelling,
self-closing versus paired elements, optional viewBox, title IDs, optional ARIA
attributes and legend order are not inferred from a reference. Legend groups
are permitted; strike circles themselves must remain direct root children.
Hex case, equivalent RGB fills, inline fill styles and pixel-unit dimensions
are accepted. No success-output silence requirement is added. Usage may go to
either output stream, with one ordinary line ending or none. Input-error text
has the required Error: prefix, without invented wording or error precedence;
only the source-specified bad-argument exit is fixed to one.

These are bounded automated engineering checks, not a complete SVG renderer,
a proof against every malicious program, a formal R5/R6 qualification, an
independent human judgment, or a change to any prior result. The illustrative
map is not an operational lightning warning system.

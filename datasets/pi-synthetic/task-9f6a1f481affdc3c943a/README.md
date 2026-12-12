# Clarified CommonJS frost-warning task

Read `public/task.txt`: it contains the exact initial request and all four complete
source-user clarifications, supplied up front. The source user is simulated.
This is the same goal and same inventory identity, not an additional task, a
historical initial-only replay, or an approval of an older evaluator.

## Delivery and evaluation

Create the requested `crop-frost.js` module in an empty starter workspace.
No product CLI, private helper, acceptance-test file, report filename or fixed
answer formatting is added to the request. The checker itself executes the
source-requested 0°C/1°C examples and all three empty-array combinations; its
`empty-inputs-and-source-demonstrations` result shows the actual returned values.
This retained execution evidence is not a claim about a historical Agent run or
an independent judgment of a free-form final answer.

Use the repository's `swe_sessionsift.dataset_packages` verify, prepare, check
and self-test commands. `package.json` binds every payload, the exact SDK and
evaluator implementation, and the official Node 22.23.3 Linux/amd64 image.
On Windows use `--wsl-distro Ubuntu-24.04`. Image acquisition is an explicit setup
step; evaluation never pulls images, installs dependencies, or uses the network.

Only public input files belong in the agent workspace. Reference code and
evaluator resources remain hidden. The immutable host checker launches the actual
submission under Node's filesystem-permission boundary; a submitted test suite
cannot replace its assertions. The module does not need a writable temporary
directory. Each behavioral group has a 10-second bound.

## Deliberately unconstrained behavior

Array order, object-key order, module-export enumerability, additional exports,
and input-array mutation are not source requirements. Removed/unknown options
may be ignored or rejected with TypeError, but cannot alter warnings.
The suite does not invent precedence for empty input combined with a separate
invalid argument, or require any private historical interface or severity band.
It checks the real date and numeric examples, schema, threshold equality, margin,
two severity labels, exact displayed values, invalid crops/margins, sparse arrays
and valid empty arrays. Controls include harmless implementations as well as
substantively incorrect submissions.

These are bounded automated checks, not a proof against every malicious program,
formal R5/R6 results, historical score repairs or independent human approval.
The numerical gardening example is not agronomic or crop-protection advice.

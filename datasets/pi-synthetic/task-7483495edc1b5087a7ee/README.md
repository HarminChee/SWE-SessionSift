# Runnable Python task package

Read `public/task.txt`. The starter workspace is empty: the request creates a new
standalone program. Any actual additional user clarifications are explicitly supplied
after the original request; this is not a claim of historical interaction replay.

The exact reference, selected native tests, declared controls and immutable runtime
are bound by `package.json`. Use the repository dataset package CLI to prepare a fresh
workspace, check an actual submission, and run the reference/negative self-tests.
No dependency download or installation occurs during evaluation.

Keep the package, references and evaluator outside the agent's filesystem. Only the
request and prepared public inputs belong in its context. These are finite, explicit
native tests, not historical R5/R6 results or a proof against malicious submissions.
See the dataset README for the complete commands and external runtime setup.

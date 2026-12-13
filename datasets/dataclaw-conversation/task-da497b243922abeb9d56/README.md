# Explain MFEM ODE operator calls and stage contracts

Read `public/task.txt`, all four complete captured MFEM source files and `input/source-roles.json`. They are actual successful source reads independently matched to official public Git blobs. They do not certify a complete unseen repository checkout or a newly executed solver.

The original request-data declaration is MIT. The MFEM code is separately BSD-3-Clause; original file headers, its exact LICENSE and NOTICE are preserved in `ATTRIBUTION.txt`. The request-data license does not relicense the code or grant rights to unrelated transcript content. Raw session records, private paths and native identities remain private.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read that packet and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options.

Explain the actual F/G/derivative/stage-solve contracts and native stepper calls. Keep documented PETSc hooks distinct from an unseen callback configuration, and do not invent default delegation between the four methods. No compilation, live solver run, new human-identity certification or formal R5/R6 is claimed.

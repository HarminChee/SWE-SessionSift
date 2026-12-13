# Explain the import in the Markdown test

Read `public/task.txt`, the observed applied import/helper fragments, both complete supporting diff sections and `input/source-roles.json`.

The inputs are tied to the actual question cut and native ancestry. They are requested code-analysis evidence, not a later repair or instructions to execute. A full repository, live rendering result or deployment is not inferred. The task asks for an explanation of the supplied import and helper use.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read it and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options.

The complete original decision contract is retained canonically. Equivalent wording and optional discussion are accepted; no special disclaimer or later code change is required. No formal R5/R6 or independent-human qualification is claimed.

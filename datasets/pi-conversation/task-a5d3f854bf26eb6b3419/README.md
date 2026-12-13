# Explain the supplied editor changes

Read `public/task.txt`, both complete requested file-diff sections and `input/source-roles.json`.

The user explicitly asks about these already-observed changes and their loading behavior. The diff is legitimate analysis input, not a repair answer supplied to an implementation task. Both original questions and the complete selected diff sections were bound to the actual native capture and ancestry. No unseen repository snapshot, copy operation, runtime performance or deployment is inferred.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read that packet and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholder paths with actual paths; use `--help` for all options.

The original complete decision contract is retained canonically in the rubric limits. It allows equivalent wording and does not require optional examples or an unasked disclaimer. The task asks for explanation, not editing or executing the product. No formal R5/R6 or independent-human qualification is claimed.

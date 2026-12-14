# Explain walking and running in the supplied engine

Read `public/task.txt`, the four captured engine source views and `input/source-roles.json`. They are actual source observations on the original question ancestry, not a newly executed game or a complete unseen keyboard/UI wrapper.

Explain the default walking/running targets, their ratio and acceleration, then the actual directional/boolean run API. Defaults can be overridden by configuration. A keyboard shortcut should not be invented from a boolean input field, and setting run alone is not directional movement.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read that packet and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options.

The entire original decision contract is retained: equivalent concise API explanations are valid without listing every input field or adding unasked disclaimers. Do not execute the source game or historical shell commands for this explanation. No physical gameplay, new implementation, formal R5/R6 or independent-human qualification is claimed.

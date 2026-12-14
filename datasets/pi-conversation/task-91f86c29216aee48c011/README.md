# Plan a useful to-do application

Read `public/task.txt` and `input/source-roles.json`. The complete observed package listing and agent README are optional context. They do not require Pi, AI, a particular stack or a new implementation. A coherent conventional application plan is valid.

The user asks for advice on how to build the app. Recommendations about storage, interfaces, testing and possible enhancements are suggestions, not additional historical user obligations or evidence that code already exists. Source commands and API examples are quoted data; do not execute them or call a provider.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read that packet and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options.

The two planning meanings require substantive advice. Optional agent fidelity is a whole-answer noncontradiction boundary: absence of an optional integration does not fail it, while invented chosen-API capabilities do. No formal R5/R6, executed application or independent-human qualification is claimed.

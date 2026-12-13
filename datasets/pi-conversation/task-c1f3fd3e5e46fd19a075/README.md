# Explain faux providers in agent tests and parallelism

Read the unchanged question, preceding user context, complete questioned proposal, observed test/configuration files and `input/source-roles.json`.

The earlier proposal is quoted context, not adopted implementation truth. Only its exact generated assistant display-label prefix is replaced with neutral attribution; every substantive character is retained. Mock thinking blocks in the test file are source-code fixtures, not captured private model reasoning. No product tests or provider calls are executed for this question.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read that packet and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options.

The rubric keeps test-local provider scope, actual orchestration coverage, separate live-provider fidelity and the ambiguity of parallelism distinct. It does not impose a new repository testing policy or claim a scheduler configuration. No formal R5/R6 or independent-human qualification is claimed.

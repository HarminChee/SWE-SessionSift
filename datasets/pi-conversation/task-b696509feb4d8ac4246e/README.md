# Explain launching the locally added model

Read `public/task.txt`, the complete captured launcher/package/help/listing views and `input/source-roles.json`. The requested answer explains a source-checkout command. It does not request a new provider call, authentication experiment, global installation or release/publish operation.

The provider/model spelling is exact captured registry evidence, not a guarantee that a remote service is currently available. Credential names in the source script are variable identifiers, not supplied credentials. Do not run the script, unset current environment variables or invoke a model merely because those examples are present.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read that packet and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options.

Explain the actual checkout launcher, local prerequisites and discovery/print options, keeping registry visibility separate from authenticated inference. No source commands, native product execution, formal R5/R6 or independent-human qualification are claimed.

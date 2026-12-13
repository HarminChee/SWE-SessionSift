# Hub development CLI: captured-configuration guidance

Read `public/task.txt`, the complete captured package/build configurations, the observed CLI first line and `input/source-roles.json`.

The configuration bytes are tied to actual native tool outputs and independently matching public Git blobs. These are observed source views, not a new installation, build, network operation or credential check. The source question asks for invocation guidance; no product execution is part of this evaluation.

The original question is CC-BY-4.0 material. The separately MIT-licensed project code and its exact notice are identified in `ATTRIBUTION.txt`. No raw session, private native identity or personal command path is included.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source inputs, reference and rubric into a host-only packet. The operator must read them and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference answer is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

All output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Placeholder paths in these commands must be replaced with actual paths; use `--help` for the complete options.

The task-specific rubric checks a concrete source-correct workflow, the Node versus browser build route, and appropriate setup assumptions without invented execution. Equivalent concise wording is accepted. No formal R5/R6 or independent-human qualification is claimed.

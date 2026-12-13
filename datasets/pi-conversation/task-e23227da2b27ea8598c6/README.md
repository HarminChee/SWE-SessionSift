# Explain the observed terminal table renderer

Read `public/task.txt`, both complete implementation/test files and `input/source-roles.json`. They are exact captured observations independently matched to official public Git blobs, not a new runtime test or a complete unseen repository snapshot.

The six email-shaped strings are exact illustrative upstream test/comment fixtures. Their complete native, source, public-blob and target views and contexts are bound privately. Only a separate validation view masks those spans; the actual files remain unchanged. This is not a blanket allowance for emails, credentials, private identities or unindexed files.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read that packet and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options.

Ground the explanation in the actual parser, width allocation, cell wrapping, padding and terminal borders. A test title is not proof of an implemented alignment feature or a newly executed test. Equivalent concise descriptions of the real right-side padding are accepted; an unasked disclaimer is not mandatory. No formal R5/R6 or independent-human qualification is claimed.

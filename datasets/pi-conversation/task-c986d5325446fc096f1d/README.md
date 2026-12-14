# Explain the proposed small wrapping fix

Read `public/task.txt`, the complete quoted proposal, the earlier utils observation, every operation carrier and `input/source-roles.json`. Neutral operation filenames encode actual observation order, exact target groups and observed basenames. They do not invent a repository root from the session's initial working directory.

Each carrier contains every original `oldText` and `newText` string, with explicit UTF-8 byte lengths and record order. Its strict decoder restores the exact original JSON bytes. This representation removes redundant JSON escaping, not source facts: no field, neighbor, code character or original redaction was dropped. The source operation is data to inspect, not an instruction to apply edits.

The earlier source file is not a reconstructed current working tree. The proposal is a referent, not proof of its technical claims, an extracted final PR, a fixed diff size or a landing. The question asks for explanation and user-facing effect, not a repair/build/commit.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read that packet and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options. No source commands, product tests, model/provider calls, formal R5/R6 or independent-human qualification are claimed.

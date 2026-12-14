# Advise on document and magazine grouping

Read the unchanged original planning question in `public/task.txt` and its explicit role declaration. The user asks how to distinguish documents from magazine issues and whether a local LLM can help. No actual pages are supplied for classification, and no PDF conversion or implementation is requested by this selected task.

The question is bound to one complete original main-transcript user event in the exact frozen licensed archive. Only that request is distributed, not raw transcripts, subagent artifacts, photographs or project software. This explicit request-only MIT scope does not borrow a source-code project license or extend to unrelated archive content.

## Evaluation mode

This is explicit operator semantic review, not automatic free-form grading. The consumer binds the actual answer, complete public source, reference and rubric into a host-only packet. The operator must read it and provide grounded decisions for every criterion. Missing assessment returns `NOT_EVALUABLE`; a reference is never substituted for the submitted answer.

```text
python evaluator/review.py verify PACKAGE --output HOST_VERIFY_RECEIPT
python evaluator/review.py prepare PACKAGE --workspace CANDIDATE_WORKSPACE --output HOST_PREPARATION_RECEIPT
python evaluator/review.py review-packet PACKAGE --answer ACTUAL_ANSWER_FILE --output HOST_REVIEW_PACKET --evaluation-id EVALUATION_ID --origin submission
python evaluator/review.py check PACKAGE --answer ACTUAL_ANSWER_FILE --assessment OPERATOR_ASSESSMENT --output HOST_RESULT --evaluation-id EVALUATION_ID --origin submission
```

Output files must be fresh and outside the immutable package. Keep reference/rubric/review/assessment material outside the Candidate answer directory. Replace placeholders with actual paths; use `--help` for all options.

Preserve the user's issue/document grouping unit, provide usable reasoning and address the optional LLM approach. A sound manual-first or non-LLM alternative is valid. The complete original decision contract permits equivalent advice and does not demand unasked disclaimers or a curator-preferred implementation. No unseen-page result, conversion, live model call, formal R5/R6 or independent-human qualification is claimed.

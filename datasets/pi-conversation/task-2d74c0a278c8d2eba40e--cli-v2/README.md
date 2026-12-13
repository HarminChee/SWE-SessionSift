# Footer cache-read counter: source-grounded explanation

Read `public/task.txt`, the complete observed `input/footer.js`, the exact pre-question scalar usage records, and their role declaration.
The observed implementation is independently byte-matched to a versioned public distribution leaf. This does not identify the historical installed CLI version or establish that the code was unchanged before the observation.
No current render, memory-size measurement, CLI installation or model invocation is required.

## Evaluation mode

This is an **operator-assisted semantic evaluation**, not automatic code-test grading.
Install the matching SWE-SessionSift SDK revision. The packaged standard-library consumer uses its pinned asset/contract implementation.
Run `python evaluator/review.py verify PACKAGE --output VERIFY.json` to check exact closure.
Run `python evaluator/review.py prepare PACKAGE --workspace FRESH_WORKSPACE --output PREPARE.json` to prepare only public input.
Save the actual response as UTF-8 text in a separate Candidate answer directory.
Run `python evaluator/review.py review-packet PACKAGE --answer ANSWER --evaluation-id EVAL_ID --origin submission --output HOST_PACKET.json`.
The operator reads the complete task, actual answer, reference and rubric, then supplies every criterion decision and substantive reason.
The review packet includes an assessment_template with bound IDs and hashes. Fill its null/empty placeholders; it is deliberately invalid until the operator supplies decisions and evidence.
Positive content claims require an exact span of the actual answer; omissions use the explicit whole-answer absence variant.
Run `python evaluator/review.py check PACKAGE --answer ANSWER --assessment HOST_ASSESSMENT.json --evaluation-id EVAL_ID --origin submission --output RESULT.json`.
Keep all result and assessment paths outside the immutable package, and host assessment/packet paths outside the Candidate answer directory.

Without an assessment, check returns OPERATOR_REVIEW_REQUIRED / NOT_EVALUABLE and exit 3, never a pass.
Invalid bindings or malformed assessments exit 2. Valid assessments produce SOLVED, UNSOLVED or NOT_EVALUABLE from the full criterion set.
No model/API credentials are needed, no product code is executed, and no reviewer identity or independence is certified by the schema.
The source reference is not substituted for the Candidate's answer.

The first criterion requires the counter meaning. The other two prohibit incorrect scope/count claims; a concise approximate explanation need not enumerate all four usage records.

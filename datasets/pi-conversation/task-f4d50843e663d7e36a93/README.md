# Notes index and scope: operator-reviewed design question

This package preserves one conversation-derived request. Human identity is not independently certified.
Read `public/task.txt` and `input/request-role.json`. All four original user messages are provided in order, including the final correction accepting a cross-workbook scratchpad. No product code, live data or deployment is required.
Only public task/input files belong in the Candidate workspace. Keep the reference, rubric and review packet host-only.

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

The first three rubric items cover requested content. The remaining item is a noncontradiction boundary, not a demand for a particular storage design or an extra disclaimer.
The rubric binds each criterion's evidence policy. Required positive content needs an actual answer span; a noncontradiction boundary may instead use whole_answer_noncontradiction with the complete actual-answer hash and a substantive review reason.

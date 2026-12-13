# Session-resume specification document

Read `public/task.txt`, the complete `input/adopted-plan.txt` and `input/delivery-role.json`.
The user explicitly adopts the plan's target behavior and asks for a written specification. Claims about today's code in that earlier plan are not independent implementation evidence.
The reference under `reference/answer.txt` is the exact complete retained specification artifact, not its short completion message.
**For grading, pass the actual delivered specification file as `--answer`.** Do not substitute a chat reply saying that another file exists. A different useful UTF-8 document filename is allowed.
No UI implementation, deployment, repository mutation or live Office/WebView shortcut verification is requested.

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

Four rubric items concern the substantive document and adopted behavior. The remaining item is a noncontradiction boundary, not an extra mandatory disclaimer.

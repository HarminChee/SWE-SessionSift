# SWE-SessionSift and SiftBench

**SWE-SessionSift** is the framework. **SiftBench** is the set of cases built for the study. The [pipeline figure](assets/pipeline.png) shows how the study connects requests, evidence and evaluation.

## Study population

| Source | Developer sessions | Admitted cases | Execution-ready cases |
| --- | ---: | ---: | ---: |
| Open source | 10,476 | 5,728 | 5,526 |
| Microsoft product repositories | 2,184 | 1,224 | 1,187 |
| **Total** | **12,660** | **6,952** | **6,713** |

The open source sessions come from DataClaw, Pi-staging and SWE-chat. The product sessions come from 23 Microsoft repositories. The paper reports results on 1,560 sampled cases and a separate comparison of 480 task families with single-turn and multi-turn versions.

The SiftBench cases built from open-source sessions are under internal review at Microsoft. We plan to publish them shortly after approval.

The framework package contains the implementation and the Agent Skill. Microsoft internal sessions, product cases, evaluator evidence, credentials and run logs remain private. The [MIT license](../LICENSE) applies to the framework. Third-party inputs retain their own terms.

## How the implementation maps to the paper

| Paper stage | Public implementation | Host responsibilities |
| --- | --- | --- |
| A · Recover intent | [Normalize events](../src/swe_sessionsift/sources.py) and [check requests](../src/swe_sessionsift/recovery.py) against source order and exact quotes. | Select a goal, record requirements and decide when information can be released. |
| B · Build a case | Link claims to evidence, [calibrate](../src/swe_sessionsift/qualification.py) the evaluator and freeze the reviewed case. | Supply authorized files, the evaluator configuration, controls and two independent reviews. |
| C · Evaluate | [Capture each turn](../src/swe_sessionsift/execution.py), [check the submission](../src/swe_sessionsift/evaluators.py) and [audit the score](../src/swe_sessionsift/store.py). | Isolate the candidate, provide the agent and configure any model or native execution backend. |

### Interaction

The paper describes policies that can respond to particular observations, requests or approvals. The built-in multi-turn policy covers the sequential case. Each submission releases the next approved request and its files. Tasks with conditional branches require a policy integration that preserves the original triggers. Keep a conditional approval private until its trigger occurs.

### Acceptance

A criterion links the original requirements, cited claims and the rules for a verdict. Modification tasks can use behavioral checks or regression tests. Analytical tasks can use exact checks for structured results or [two judges](extensions.md#two-model-judges) for evidence-based claims. The study uses GPT-5.4 for coverage and Gemini-3.8 Flash for contradiction. The public API accepts host-configured adapters. It does not select a provider or discover credentials.

The public implementation supports regular files, binary assets and executable modes. [Git snapshots](protocol.md#2-recover-a-draft) require a local commit. Prepare dependencies in a pinned image for offline [native execution](agents.md#candidate-mcp).

## Reproducible runs

Record the Git commit, evaluator binding, model and adapter versions, and image digest with each study. Keep the same implementation between calibration and scoring. A new implementation requires a separate calibration. To audit earlier runs, retain their original environment and receipts.

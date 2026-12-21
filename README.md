<p align="center">
  <a href="#quickstart"><img src="docs/assets/sessionsift-wordmark.svg" width="508" alt="SWE-SessionSift"></a>
</p>

<p align="center">
  <em>Turn real developer sessions into executable tasks for evaluating software agents.</em><br>
  Work by <img src="docs/assets/microsoft.svg" width="15" alt=""> <strong>Microsoft</strong>
</p>

<p align="center">
  <a href="https://arxiv.org/abs/2612.20146"><img width="156" alt="Paper on arXiv" src="https://img.shields.io/badge/arXiv-2612.20146-B31B1B?style=for-the-badge&amp;logo=arxiv&amp;logoColor=white&amp;labelColor=252F40"></a>
  <a href="LICENSE"><img width="107" alt="MIT License" src="https://img.shields.io/badge/license-MIT-167D71?style=for-the-badge&amp;labelColor=252F40"></a>
  <a href="#quickstart"><img width="131" alt="Python 3.10 or later" src="https://img.shields.io/badge/python-3.10%2B-316FA2?style=for-the-badge&amp;logo=python&amp;logoColor=white&amp;labelColor=252F40"></a>
  <a href="https://github.com/HarminChee/SWE-SessionSift/actions/workflows/ci.yml"><img width="119" alt="Framework checks on main" src="https://img.shields.io/github/actions/workflow/status/HarminChee/SWE-SessionSift/ci.yml?branch=main&amp;label=CI&amp;style=for-the-badge&amp;logo=githubactions&amp;logoColor=white&amp;labelColor=252F40"></a>
</p>

<p align="center">
  <a href="#quickstart"><strong>Quickstart</strong></a> ·
  <a href="#agent-skill">Agent&nbsp;Skill</a> ·
  <a href="#mcp">MCP</a> ·
  <a href="#documentation">Docs</a> ·
  <a href="#citation">Cite</a>
</p>

<p align="center">
  <a name="environment-engineering-for-coding-agents"></a>
  <strong>Environment Engineering for Coding&nbsp;Agents</strong> <sub>·&nbsp;Part&nbsp;3&nbsp;of&nbsp;3</sub>
</p>

<p align="center">
  <a href="https://github.com/microsoft/RepoLaunch/tree/main"><img width="32%" src="docs/assets/trilogy/repolaunch.svg" alt="Part 1 · RepoLaunch. Set up dependencies, build the project, and run its tests."></a>
  <a href="https://github.com/microsoft/RepoLaunch/tree/change2task"><img width="32%" src="docs/assets/trilogy/change2task.svg" alt="Part 2 · Change2Task. Turn merged pull requests into executable tasks with patches."></a>
  <a href="#recover-tasks-from-a-session"><img width="32%" src="docs/assets/trilogy/swe-sessionsift.svg" alt="Part 3 · SWE-SessionSift. Build tasks from real sessions and study agent performance."></a>
</p>

<p align="center">
  <a href="docs/assets/pipeline.png"><img src="docs/assets/pipeline.png" width="100%" alt="Figure 2 from the paper. Recover the developer’s intent, build a case with evidence and checks, then evaluate the agent against the frozen case."></a>
</p>

**SWE-SessionSift** connects each request to the information available at that turn and to the checks that decide success. It supports both single-turn and multi-turn tasks.

> *Why did this message never reach the service?*<br>A plausible explanation can still miss the log entry that rules out a competing cause. How do you test whether an agent found the evidence that matters?

- **Modification tasks** change code, configuration or documentation. Run regression tests or check file contents and permissions.
- **Analytical tasks** produce diagnoses, explanations, reviews, plans or query results. Check exact results or compare claims with repository and runtime evidence.

## <img src="docs/assets/icons/quickstart.svg" width="32" alt="">Quickstart

The core runs locally with **Python 3.10+** and the standard library. You can inspect a session without Docker, a model account or a dataset download.

```sh
git clone https://github.com/HarminChee/SWE-SessionSift.git
cd SWE-SessionSift
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
swe-sessionsift doctor
```

*On Windows PowerShell*, activate the environment with `.\.venv\Scripts\Activate.ps1`.

<details>
<summary><strong>Install from GitHub without a checkout</strong></summary>

```sh
python -m pip install "swe-sessionsift @ git+https://github.com/HarminChee/SWE-SessionSift.git@main"
swe-sessionsift doctor
```

For a reproducible study, replace `main` with the full commit hash before calibrating your evaluator.

</details>

### Inspect your first session

Run `swe-sessionsift contract` to see the input fields. Put an authorized session export in a private directory using the [source format](docs/protocol.md#1-normalize). The top-level JSON key is `source`.

```sh
swe-sessionsift normalize --input /path/to/source.json --output .sessionsift/session.json
swe-sessionsift anchors --input .sessionsift/session.json
```

The second command lists user messages in order, with their original IDs and human attribution. Choose one goal that can be evaluated independently.

### Recover tasks from a session

Add your approved inputs, evidence and curator details to the [recovery input](docs/recovery.md#local-recovery). Run locally to get a private draft or a review reason for each goal.

```sh
swe-sessionsift recover --input private/recovery.json --output private/drafts.json
```

Inspect the requirement ledger, [conditional user replies](docs/recovery.md#conditional-release) and [claim-level evidence](docs/extensions.md#two-model-judges) before calibration.

**Next** &nbsp; [Build and qualify a case](docs/quickstart.md) · [Connect a Python agent](docs/extensions.md#candidate-harness) · [Run a case and verify its score](docs/quickstart.md#4-run-and-audit)

## <img src="docs/assets/icons/skill.svg" width="32" alt="">Agent Skill

The [skill](.agents/skills/swe-sessionsift/SKILL.md) ships with the Python package. Clients that discover `.agents/skills` can use it directly in this checkout. To add it to another project, run this command from that project's root with the CLI on your path.

```sh
swe-sessionsift install-skill --to .agents/skills
```

Then ask your agent to work with an authorized export.

> Use SWE-SessionSift to inspect this session. Find one developer request, trace its requirements to the original messages, and show which evidence would let us check the answer. Flag anything that must stay hidden until a later turn. Stop before qualification.

## <img src="docs/assets/icons/mcp.svg" width="32" alt="">MCP

Install the optional Model Context Protocol (MCP) integration from the checkout.

```sh
python -m pip install -e ".[mcp]"
swe-sessionsift-mcp --role curator
```

The server waits for a client on standard input. To have your client start it, use the [generic config](examples/mcp.json) or [VS Code config](examples/mcp.vscode.json).

| Role | Access |
| :--- | :--- |
| **Curator** | Inspect the input format, normalize sessions, prepare drafts and inspect review packets. |
| **Candidate** | See only released inputs, work on allowed files and submit an answer. Native commands require an explicitly selected Docker image. |

Use a fresh, isolated client for the candidate. Keep the case file, private evidence and scoring tools on the host. [Configure the two roles →](docs/agents.md)

## <img src="docs/assets/icons/docs.svg" width="32" alt="">Documentation

| Guide | Use it to |
| :--- | :--- |
| [Case construction](docs/quickstart.md) | Take a session through calibration, independent review and scoring. |
| [Protocol](docs/protocol.md) | Look up record fields, controls, evaluator choices and exit codes. |
| [Python integrations](docs/extensions.md) | Write a source adapter, candidate harness or evaluator. |
| [Agent setup](docs/agents.md) | Install the skill and connect separate curator and candidate clients. |
| [Validation](docs/validation.md) | Run tests and Docker checks, build a wheel or [view the latest CI runs](https://github.com/HarminChee/SWE-SessionSift/actions/workflows/ci.yml). |

## <img src="docs/assets/icons/cite.svg" width="32" alt="">Citation

**[SWE-SessionSift: Sifting Real Developer Session into Software Agent Tasks](https://arxiv.org/abs/2612.20146)**<br>
Haomin Qi, Xingliang Wang, Siyu Chen, Xin Zhang, Yu Kang, Pengfei Gao, Qingwei Lin and Saravan Rajmohan<br>
*arXiv:2612.20146 · 2026*

<details>
<summary><strong>Copy BibTeX</strong></summary>

```bibtex
@misc{qi2026swesessionsiftsiftingrealdeveloper,
  title={SWE-SessionSift: Sifting Real Developer Session into Software Agent Tasks},
  author={Haomin Qi and Xingliang Wang and Siyu Chen and Xin Zhang and Yu Kang and Pengfei Gao and Qingwei Lin and Saravan Rajmohan},
  year={2026},
  eprint={2612.20146},
  archivePrefix={arXiv},
  primaryClass={cs.SE},
  url={https://arxiv.org/abs/2612.20146},
}
```

</details>

---

<p align="center">
  <a href="#quickstart">Quickstart</a> &nbsp; · &nbsp; <a href="CONTRIBUTING.md">Contributing</a> &nbsp; · &nbsp; <a href="LICENSE">MIT License</a> &nbsp; · &nbsp; <a href="NOTICE">Attribution</a>
</p>

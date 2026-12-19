# Contributing to SWE-SessionSift

For a bug report, include your operating system, the output of
`swe-sessionsift doctor`, the smallest reproduction you can share and the
result you expected. Use an invented example. Keep developer sessions,
private repositories, credentials and evaluation records out of issues,
pull requests and test fixtures.

## Working on a change

1. Follow the [quickstart](README.md#quickstart) to create a virtual environment.
2. Install the development tools and run the [local checks](docs/validation.md#default-suite).
3. Add a regression test for the behavior you changed. For evaluation changes,
   include a failing control and check that the public view still hides future
   turns and private evidence.
4. Open a pull request describing the change and the tests you ran. Mention
   whether Docker tests ran and which platforms you checked.

## Where to make changes

| Area | Start here |
| --- | --- |
| Session recovery and citations | [Construction](src/swe_sessionsift/construction.py) and [evidence](src/swe_sessionsift/evidence.py) |
| Multi-turn interaction | [Release policy](src/swe_sessionsift/policy.py) |
| Acceptance and scoring | [Evaluators](src/swe_sessionsift/evaluators.py) and [qualification](src/swe_sessionsift/qualification.py) |
| CLI, MCP and the Agent Skill | [Agent setup](docs/agents.md) and the [shared protocol](docs/protocol.md) |

Keep decision rules in the Python package so the CLI, MCP tools and skill
agree. For changes to a saved record or release policy, include a replay
test for a previously frozen case.

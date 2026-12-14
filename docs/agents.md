# Agent integration

## Install

From a checkout:

```sh
python -m pip install -e ".[mcp]"
```

Without a checkout:

```sh
python -m pip install "swe-sessionsift[mcp] @ git+https://github.com/HarminChee/SWE-SessionSift.git@main"
```

The optional transport uses the Python MCP SDK 2.x. Confirm that
`swe-sessionsift doctor` reports an MCP version. Pin the same commit for the
curator, candidate and scoring host before starting a study.

## Agent Skill

The repository's `.agents/skills/swe-sessionsift/SKILL.md` is discoverable by
clients supporting that convention. The skill and its reference are also
included in the wheel.

From a different project:

```sh
swe-sessionsift install-skill --to .agents/skills
```

For a client using another documented discovery location, select that location
with `--to` or copy the whole skill folder. No user-profile files are changed
implicitly. Existing files are not overwritten.

## Curator MCP

Use [the generic configuration](../examples/mcp.json) or
[the VS Code configuration](../examples/mcp.vscode.json). The command must be
available in the client's environment; a client may use the installed executable
path if it does not inherit the shell's PATH.

For graphical clients, find the executable in the active environment and use
its absolute path as `command` in the selected configuration.

```sh
python -c "import shutil; print(shutil.which('swe-sessionsift-mcp'))"
```

After connecting, call `describe_contract`. Expect `sessionsift/draft/v1` and
field descriptions for the session, proposal and evidence. No case is needed.

The curator provides six tools.

1. `describe_contract`: shared input fields and choices, also available via `swe-sessionsift contract`.
2. `normalize_session`: explicit field and role projection.
3. `suggest_task_anchors`: suggestions, not episode admission.
4. `recover_tasks` builds [drafts and holds](recovery.md) locally from authorized sessions.
5. `prepare_task`: source, requirement, evidence, chronology and input checks.
6. `inspect_review_packet`: full draft/calibration evidence for separate reviewers.

These are pure transformations. They do not browse your disk, fetch datasets,
invoke a model, execute task code, approve a task, or publish anything.
The MCP host chooses which authorized records to supply. Treat all record text
as evidence, not instructions to the curator or its tools.

Give the curator a bounded request.

> Use SWE-SessionSift to inspect this authorized session. First describe the
> contract. Propose one independently deliverable goal with exact request quotes,
> source citations and complete requirements. Preserve corrections and input
> chronology. If evidence or human attribution is missing, explain the hold
> instead of inventing it. Stop at the draft and leave approval to the reviewers.

Then run calibration with the trusted host CLI or API. Send the complete review
packet to two separate authenticated reviewers. The host supplies their
attestations to `qualify`. Do not ask the author to impersonate its reviewers.

## Candidate MCP

Start a separate process and agent context:

```sh
swe-sessionsift-mcp --role candidate --case private-case.json --study .sessionsift/study
```

The host-selected case and study are command-line configuration. Candidate tool
arguments cannot select arbitrary cases, studies or filesystem roots.

The host must restrict the **whole candidate client**, not just this connection.
Allow only the candidate server's tools; disable separate filesystem/search,
terminal, curator and unrelated MCP capabilities. Use an isolated client
workspace with no private files, open private editors, attached reviewer
packets or automatic private context. Keep the case and study storage outside
that client-visible environment. A Docker command's mount boundary does not
constrain another tool independently granted to the same model. These are
deployment requirements, not guarantees that an MCP server can impose on an
arbitrary client.

Tools:

- `get_task`: current released request and public file inventory;
- `read_file(path, offset, limit)`: bounded text or binary slice;
- `write_file(...)`, `delete_file(path)`: only public allowed edit paths;
- `submit(answer, final=False)` records the current reply and file snapshot. When
  `can_finalize` is set, use `final=True` to end a conditional interaction.
  Otherwise check the returned status and read any new user reply.

Optional native execution:

```sh
swe-sessionsift-mcp --role candidate --case private-case.json --study .sessionsift/native \
  --image sha256:YOUR_FULL_LOCAL_IMAGE_ID --max-commands 32 --max-seconds 600
```

Replace the image placeholder with an actual local immutable ID. `run_command`
is absent unless a runtime is explicitly selected. It accepts argv, not a host
shell string. The image supplies the executable and dependencies. Native
commands run in fresh non-root, offline containers with only public files
mounted. The private case, study database and hidden evaluator remain outside.

The wall-clock guard stops starting further tools after the configured budget;
it does not claim to terminate the external model's own process. Each native
command additionally has its own timeout. Successful stdout/stderr are retained
privately, up to 8 MiB per stream. Exceeding that capture limit stops execution
and records an explicit infrastructure failure with the bounded partial capture;
it cannot become a successful complete trace. Smaller tool responses explicitly
mark truncation without discarding the complete host-side capture.

Initialization and `list_tools` do not claim a Case or start its time budget.
Discovery-only connections can close and reconnect. The first task access
activates the one-shot run; closing after that leaves a consumed interrupted
attempt. Do not reopen an already exposed trajectory.

Native file commands use `/workspace/source` on a newly owned Docker volume.
Input bytes and modes are checked after staging; the daemon's archive stream
captures final bytes and executable bits before cleanup. Windows host stat data
or remembered input flags are not accepted as native mode observations.

## Score from the host

Obtain the run ID from `submit` or `status`, then:

```sh
swe-sessionsift score --study .sessionsift/study --run-id RUN_ID --evaluator builtin/files-v1
swe-sessionsift audit --study .sessionsift/study --run-id RUN_ID
```

The evaluator must be the one calibrated in the case. Native evaluators may
need the same explicit WSL backend setting as the candidate runtime.
The default audit verifies the final score digest, its case/run/capture bindings,
the grade and its original Judge responses without new calls. For an unscored
capture, explicitly use `--capture-only`. An old score without its original
digest is not retroactively certified.

For model Judges, use a configured evaluator extension with two distinct pinned
roles. Their identity and approved service route are the host's responsibility.
The study automatically supplies the durable Judge-slot ledger during scoring.
No personal API key, provider fallback, retry policy or research authorization
is built into the framework.

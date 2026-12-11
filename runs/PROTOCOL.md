# Run protocol (fixed before the first scored run)

Task: `gruesomegpt/nidaba-courier-pune-kuwait` from the Harbor hub, run locally with Harbor 0.28.0.
The only change to the task is `bench/patch_task.py`: it moves the mailbox token from a literal in the MCP
header to `${LOGIBENCH_MCP_TOKEN}` because Harbor 0.28 rejects literal credentials. Same server, same token.
Patched task.toml sha256: `0b7389212f215c0d…`.

Agent: Harbor's `claude-code` agent, model `anthropic/claude-opus-5-5`, Claude Code's default effort and
Harbor's default permission mode. Signed in with a Claude subscription token (`CLAUDE_FORCE_OAUTH=1`); the agent
phase only ever sees a placeholder API key. The task's own 60-minute agent timeout applies.

Arms, two runs each, interleaved (bare+memory, prepared+bare, memory+prepared), at most two at once:

| Arm | What the agent gets on top of the task instruction |
|---|---|
| bare | nothing |
| prepared | `bench/prompts/prepared.md`: up to 15 minutes to study the mailbox history first (sha256 `543ccc2766254b94…`) |
| memory | `runs/memory/desk-memory.md`, compiled by `bench/desk_memory.py compile` (sha256 `36fa46650ca46c4b…`) |

The memory is built from the task's own history dump (`task/environment/history/02-data.sql.gz`, loaded with
`bench/load_history.py`) with the visibility rule the task's mailbox server applies before the first event:
tenant, environment, mailbox grants, date before the cutoff, not deleted, not a draft, not a withheld case message.
The builder contains no customer, supplier, route or case string. Checks before the runs: no case subject words or
reference numbers in the memory, no message at or after the cutoff, no withheld message.
The memory file itself is task data and stays out of git.

Agent runs use `--disable-verification`. Scoring happens afterwards with `harbor job regrade` and the task's
unmodified verifier (`tests/test.sh` → `tests/judge.py`), within a budget of 9 judge calls.
The answer key (`tests/contract.json`) is not opened until every run is scored.

## Operational log

- 2026-12-11 04:58 IST, round 1 attempt 1: both runs failed before the agent's first call. The Mac slept with
  its lid closed and the containers could not resolve `downloads.claude.ai` to install Claude Code
  (`NetworkConnectionError`). Kept in `jobs/failed-sleep/`. Runs now go with `caffeinate` and the lid open.
- 2026-12-11 13:46 IST, round 1 attempt 2: both runs failed in agent setup (`AgentSetupTimeoutError`, 360 s)
  while two Claude Code downloads shared a slow connection. Kept in `jobs/failed-setup/`. From attempt 3 on,
  runs pass `--agent-setup-timeout-multiplier 5` (30-minute install limit). This changes only how long the
  install may take; the agent's 60-minute task timeout and everything it sees are unchanged.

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
- 2026-12-11 14:12 IST, round 2: the second bare run and the first prepared run failed in agent setup
  (`NetworkConnectionError`) after the lid was closed at 14:12 on battery and the Mac went into clamshell
  sleep. Kept in `jobs/failed-sleep-2/`; both are re-run unchanged.

## Follow-up arm, added after the first desk-memory run (exploratory, not part of the frozen design)

Registered 2026-12-11 15:30 IST, after `memory-1` and `bare-1` had run and before any judge call; the answer key
(`tests/contract.json`) is still closed.

What `memory-1` showed: at the first event it asked zukazavo, bepulola and vudivusolutions and left out
voterifreight, the desk's most-asked supplier. The frozen memory had told it that voterifreight priced 28 of 143
requests and gave "no price" on this customer's previous DDP courier job. Both statements are false in the history:

1. **Reply linking.** Jobs were grouped by exact subject. voterifreight's system appends a reference to every reply
   (`… SDRO-231143`, `… eayj-373040`), and the desk's ticket system appends `|| SRN-…`, so most priced replies
   landed outside their job. Fix: `job_families()` groups a subject with the subjects that extend it after a
   separator when both started within 14 days. Hand check: 15 of 15 randomly sampled new links are the supplier's
   quote for that job ("Please find attached quote for the subject cargo"), each within hours of the request.
   Effect: voterifreight priced 91 of 128 requests, not 28 of 143; priced jobs 100 of 141, not 40 of 158.
2. **Open reply windows.** Requests sent within the 7-day reply window before the cutoff were labelled "no price"
   though their window had not closed. They are now labelled "no price yet".

Nothing else in the memory changes (same sections, order and limits). `bench/desk_memory.py compile --linking exact`
still reproduces the frozen memory byte for byte (sha256 `36fa46650ca46c4b…`).

| Arm | What the agent gets |
|---|---|
| memory-v2 | `runs/memory/desk-memory-v2.md`, compiled by `bench/desk_memory.py compile` (sha256 `7296ea7f9b4ab43b…`, 1,199 words) |

Leak checks on memory-v2, same as for the frozen memory: no case subject words or reference numbers, nothing dated
at or after the cutoff, none of the 24 withheld message ids. Two runs, after the six frozen runs, scored by the same
unmodified judge. Results are reported separately from the frozen arms and labelled as a follow-up made after
seeing one run of this case.
- 2026-12-11 ~15:30 IST: the reruns of the second bare run and the first prepared run stopped with
  `ApiRateLimitError` (the Claude subscription's usage limit) at events 8 and 7. Kept in `jobs/failed-ratelimit/`
  and rerun unchanged on 2026-12-12. Their first-event supplier requests were complete before the limit hit, and
  both went to zukazavo and bepulola only. These two first-event choices are reported with the live runs, marked
  as coming from incomplete runs; the runs themselves are not scored.

## Grading notes

- 2026-12-12 02:51 IST: the first grading pass failed for all six runs before the judge was called. The task's
  `tests/test.sh` reads `/artifacts/world.sqlite`; Harbor 0.28 puts a file artifact back at its declared source
  path, `/run-dir/world.sqlite`, in the separate verifier environment. Each attempt stopped at that `cp` line
  (`jobs/grades-failed/*/task__*/verifier/test-stdout.txt`), so no API call was made; the ledger records them
  as 0 calls. `bench/patch_verifier.py` changes that one path (test.sh sha256 `582383c8c85f4f03…` →
  `f0e5d74f769863c7…`). Unchanged and hashed before grading: judge.py `01fa5a038ce3fe76…`, JUDGE-BRIEF.md
  `b678f5548d4e6732…`, contract.json `51b04c782865b11a…`, score.py `87e8c073a9edd79b…`, make_packet.py
  `228ed62fdfcde120…`.
- 2026-12-12 03:05 IST: the second grading attempt (bare-1, 1 paid call) returned from the API but judge.py died
  with `KeyError: 'text'`: it reads `content[0]["text"]`, and Opus 5.5 (the judge model; thinking cannot be
  turned off) puts a thinking block first. `bench/patch_verifier.py` now also makes judge.py read the first text
  block and log `stop_reason` and token usage. Same request: model, prompt, answer key, `max_tokens` 16000.
  judge.py sha256 `01fa5a038ce3fe76…` → `399afb7cf2f73f29…`.
- 2026-12-12 03:15 IST: bare-1 graded with the patched verifier and the default judge (Opus 5.5): v6 0, v4 55;
  66,966 input and 5,994 output tokens (about $0.39). At the user's request ("use cheap models only"), every run
  is then graded with `JUDGE_MODEL=claude-haiku-5-5`, so all scores in the comparison come from one judge; the
  Opus grade of bare-1 is kept as a single cross-check. Budget raised from 9 to 10 calls to grade all eight runs
  with Haiku (about $0.01 a call). test.sh also keeps REVIEW.json and SCORE.json (logging only).
- 2026-12-12 03:40 IST: all eight runs graded with Haiku 5.5 (8 calls, $0.09); with the two Opus calls, 10 calls and
  about $0.87 in all. The answer key was opened only after every run had a score. Results are in README section 2.
- 2026-12-12 06:20–06:50 IST: checks of the task breaks, with no API cost. A fresh download of the published task has
  unchanged `tests/test.sh` and `tests/judge.py` (same sha256 as above). Harbor 0.28.0's `TaskConfig` rejects its
  task.toml ("MCP HTTP header 'Authorization' must reference credentials as ${VAR}…") and accepts the patched one.
  Two `harbor run`s with the no-op agent and a dummy `ANTHROPIC_API_KEY`: with the published verifier, test.sh stops at
  `cp: cannot stat '/artifacts/world.sqlite'` in a normal run too (the task's verifier is `environment_mode =
  "separate"`); with `fixes/verifier.patch`, it copies the state, builds the packet and reaches the judge call, which
  returns 401 for the dummy key.
- 2026-12-12: correction. The supplier comparison now counts the first events of the two runs cut short by the usage
  limit (both skipped A): 0 of 4 with the memory against 4 of 6 without, Fisher p ≈ 0.08. An earlier README version
  reported only completed runs (4 of 4, p ≈ 0.03). The GST passage now states the arithmetic only.

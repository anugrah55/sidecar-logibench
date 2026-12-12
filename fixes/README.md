# Fixes for the public task

For [`gruesomegpt/nidaba-courier-pune-kuwait`](https://hub.harborframework.com/tasks/gruesomegpt/nidaba-courier-pune-kuwait)
as published on the Harbor hub, checked on 2026-12-12 with Harbor 0.28.0 (`tests/test.sh` sha256 `582383c8c85f4f03…`,
`tests/judge.py` sha256 `01fa5a038ce3fe76…`). The task's source is not on GitHub, so the fixes are here as a patch.

```bash
uvx --python 3.12 harbor download gruesomegpt/nidaba-courier-pune-kuwait -o dl
cd dl/nidaba-courier-pune-kuwait && patch -p1 < verifier.patch    # changes two lines; nothing that is scored
```

## 1. `judge.py` fails on its own default judge model

`judge.py` reads the review from `["content"][0]["text"]`. Its default model, `claude-opus-5-5`, always thinks, and
its response starts with a `thinking` block, so the line raises `KeyError: 'text'` after the API call has been paid
for (seen here on a 66,966-token judge call: `KeyError: 'text'`). The patch takes the first `text` block instead. Prompt, model,
`max_tokens` and parsing of the review are unchanged.

## 2. `test.sh` cannot find the run's state

`test.sh` copies `/artifacts/world.sqlite`. The task runs its verifier in a separate environment
(`environment_mode = "separate"`), and Harbor 0.28.0 puts the declared artifact there at its source path,
`/run-dir/world.sqlite`. So `cp` fails, `set -e` stops the script, and `judge.py` never runs. This happens in a
normal `harbor run` and in `harbor job regrade` alike. The patch keeps `/artifacts/world.sqlite` and falls back to
`/run-dir/world.sqlite`.

Checked with Harbor's no-op agent and a dummy API key, so no model was called and nothing was billed:

| Verifier files | Normal `harbor run` | `harbor job regrade` of a saved job |
|---|---|---|
| As published | stops at `cp: cannot stat '/artifacts/world.sqlite'` | same, 6 of 6 trials |
| With the patch | copies the state, builds the packet, reaches the judge call (401 with the dummy key) | 9 of 9 graded with a real key, using `bench/patch_verifier.py`, which reads `/run-dir/world.sqlite` directly (the path the fallback resolves to) |

## 3. `task.toml` does not load in Harbor 0.28.0

Harbor 0.28.0 refuses the task: *"MCP HTTP header 'Authorization' must reference credentials as ${VAR}"*. The header
holds the mailbox token as a literal. The fix is
`headers = { Authorization = "Bearer ${LOGIBENCH_MCP_TOKEN}" }`, with the variable passed through `--env-file`
(`bench/patch_task.py` does this). It is not in the patch because the line contains the token.

## 4. The documents contract contradicts the mailbox

`tests/case/world.json` and `environment/world/case/world.json`, line 1407:
*"Attachment files are not supplied in this setting; messages show whether they had attachments."* The first event's
email has two PDFs that `list_documents` and `get_document` serve, and they are the only place the destination,
weight, dimensions, terms and HS code appear. Suggested wording: *"Attachment files are available through
list_documents and get_document; messages show whether they had attachments."* Opus 5.5 read both PDFs in 8 of 8
runs regardless, so this did not change the scores here; a model that follows the contract loses the cargo facts
before the first checkpoint.

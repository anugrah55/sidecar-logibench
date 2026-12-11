# Desk memory on LogiBench's public task

Work on Sidecar's public LogiBench task, [`gruesomegpt/nidaba-courier-pune-kuwait`](https://hub.harborframework.com/tasks/gruesomegpt/nidaba-courier-pune-kuwait).
It appears to be the case shown in Figure 5 of [Can AI Quote?](https://usesidecar.com/blog/can-ai-quote): one small parcel,
eleven emails, and the case on which Fable 5.1 missed the first two checkpoints.

Three questions, each answered with evidence from the task itself:

1. **Is the supplier choice recoverable from the desk's own mailbox?** Yes, on this desk. A time-ordered back-test on
   36 past jobs: the desk's three most-used suppliers, counted only from earlier mail, include the supplier who priced
   in 89% of jobs (95% CI 75–96%); its five suppliers cover all of them.
2. **Does giving an agent that memory change what it does on the live case?** _Live runs in progress; see
   [Live runs](#live-runs)._
3. **Is there anything in the task that works against agents?** Yes: the identity contract tells the agent that
   attachment files are not supplied, while the cargo facts exist only in the first email's two PDFs, which the
   mailbox tools do serve.

## 1. The supplier panel is in the mailbox

`bench/desk_memory.py` reads the task's own history dump and applies the visibility rule of the task's mailbox server
before the first event: tenant, environment, mailbox grants, date before the cutoff (2026-08-27 08:50:10 UTC), not
deleted, not a draft, not a withheld case message. Copies of one message across staff mailboxes are merged by RFC id,
which leaves 1,522 distinct messages from 2026-07-27 to the cutoff.

A **job** is a subject under which the desk asked an outside company for a price, in its own words, without giving
one ("Please quote your best AIR rate from BOM to …"). A supplier **priced** a job if it replied under that subject
within seven days with a price or with attached rates ("Please find attached rates for …"). That finds 158 jobs,
40 of them priced, spread over a panel of five suppliers:

| Supplier | Jobs asked | Replied | Priced |
|---|---|---|---|
| A | 144 | 62 | 28 |
| B | 11 | 8 | 8 |
| C | 11 | 3 | 2 |
| D | 5 | 4 | 3 |
| E | 3 | 2 | 1 |

The back-test replays the jobs in time order. At each priced job with at least ten earlier jobs (36 jobs, each with
exactly one supplier who priced), it ranks suppliers using only jobs, requests and replies dated before that job,
then checks where the supplier who priced landed:

| Ranking (earlier mail only) | Top 1 | Top 3 | Top 5 |
|---|---|---|---|
| How often the desk asked each supplier | 72% | 89% | 100% |
| Same-customer history first | 72% | 89% | 100% |
| Similar earlier requests (word overlap) | 72% | 89% | 100% |

On this desk, smarter rankings add nothing: the panel is small and stable, and the right move is to ask it. The
information an agent needs for supplier recall, the part of the LogiBench score worth 40 points, is sitting in the
desk's history. An agent without a memory has to rediscover it through `search_mail`, one query at a time.

`bench/desk_memory.py compile` turns the same history into the memory the agent reads (about 1,200 words): the panel
with the addresses the desk writes to and the people who send the offers, each customer's earlier requests with the
suppliers asked for them, who on the desk sends rate requests, and one real example each of the desk's rate request
and quotation. The builder contains no customer, supplier, route or case string, and the compiled file was checked
before any run: none of the live case's subject words or reference numbers, no message at or after the cutoff, no
withheld message.

## 2. Live runs

_To be filled in when the six runs and their scores are in._

Setup, fixed in [`runs/PROTOCOL.md`](runs/PROTOCOL.md) before the first run: Harbor's `claude-code` agent with Opus 5.5,
three arms with two runs each (the bare task; the task plus up to 15 minutes to study the mailbox first, as in the
post's prepared runs; the task plus the desk memory), scored afterwards by the task's unmodified verifier
(`tests/judge.py`). The answer key (`tests/contract.json`) stays closed until every run is scored.

## 3. The attachment contradiction

On the live server, in the first minutes of a run:

- `who_am_i` returns `source_contract.documents`: *"Attachment files are not supplied in this setting; messages show
  whether they had attachments."*
- The first event's email body is the customer's request and a pickup address: *"Please confirm the Courier charges
  for the attached Invoices."* No destination, weight, dimensions, incoterm or commodity.
- That email's envelope says `has_attachments: true`, and `list_documents` on it returns two PDFs, an invoice and a
  packing list, as available. They hold the facts a supplier needs: destination, 2.2 kg gross, 30 × 15 × 18 cm, one
  package, DDP, the commodity and its HS code.

An agent that believes the contract has two bad options at the first event: ask the customer for facts it could have
read, or send suppliers a request with no cargo details. The fix is one line in the contract (or making
`get_document` part of the declared contract), and it matters most for the first checkpoint, which has to be met
before any supplier reply arrives.

## Honesty notes

- One case and two runs per arm: live-run differences are examples, not estimates. The back-test is the part with a
  sample size.
- Scores here are not comparable with the post's 24-case means, Sidecar's included.
- The runs used a Claude subscription through Claude Code; costs shown are Claude Code's API-equivalent estimates.
- The only change to the task is `bench/patch_task.py`, which moves the mailbox token into an environment variable
  because Harbor 0.28 rejects literal credentials in MCP headers. Failed attempts are logged in `runs/PROTOCOL.md`.
- Task data stays out of this repository; supplier names above are replaced by letters.

## Reproduce

```bash
uvx --python 3.12 harbor download gruesomegpt/nidaba-courier-pune-kuwait -o task-download   # then move it to ./task
python3 bench/patch_task.py task .env.agent                     # writes LOGIBENCH_MCP_TOKEN
python3 -I bench/load_history.py task/environment/history/02-data.sql.gz runs/raw/history.sqlite
python3 -I bench/desk_memory.py backtest runs/raw/history.sqlite task/environment/world/case/source.json
python3 -I bench/desk_memory.py compile runs/raw/history.sqlite task/environment/world/case/source.json \
  --out runs/memory/desk-memory.md
# agent runs: add CLAUDE_CODE_OAUTH_TOKEN and CLAUDE_FORCE_OAUTH=1 to .env.agent, then
uvx --python 3.12 harbor run -p task -a claude-code -m anthropic/claude-opus-5-5 --disable-verification \
  --env-file .env.agent [--extra-instruction-path runs/memory/desk-memory.md] -o jobs/arms --job-name memory-1
python3 -I bench/inspect_run.py jobs/arms/memory-1      # what the agent did, from the audit log
bench/grade.sh jobs/arms/memory-1                       # the task's own judge; needs .env.judge
```

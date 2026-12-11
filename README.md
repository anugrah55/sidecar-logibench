# Desk memory on LogiBench's public task

Work on Sidecar's public LogiBench task, [`gruesomegpt/nidaba-courier-pune-kuwait`](https://hub.harborframework.com/tasks/gruesomegpt/nidaba-courier-pune-kuwait).
It appears to be the case shown in Figure 5 of [Can AI Quote?](https://usesidecar.com/blog/can-ai-quote): one small parcel,
eleven emails, and the case on which Fable 5.1 missed the first two checkpoints.

Three questions, each answered with evidence from the task itself:

1. **Is the supplier choice recoverable from the desk's own mailbox?** Yes, on this desk. A time-ordered back-test on
   90 past jobs: the supplier the desk asked most often, counted only from earlier mail, is the one who priced in
   91% of jobs (95% CI 83–95%); its five suppliers cover all of them. Getting there took fixing the memory
   builder, whose first version undercounted the main supplier by a factor of three.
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

A **job** is a request for rates that the desk sent to an outside company, in its own words and without giving a
price ("Please quote your best AIR rate from BOM to …"), together with everything else under that subject. Suppliers
and the desk append their own references to subjects: the main supplier's system adds a code such as `EAYJ-373040`
to every reply, and the desk's ticket system adds `|| SRN-…`. So a subject that extends another after a separator,
and started within 14 days of it, belongs to the same job. A supplier **priced** a job if it replied within seven
days of being asked with a price or with attached rates ("Please find attached quote for the subject cargo"). That
finds 141 jobs, 100 of them priced, spread over a panel of five suppliers:

| Supplier | Jobs asked | Replied | Priced |
|---|---|---|---|
| A | 128 | 114 | 91 |
| B | 10 | 8 | 8 |
| C | 11 | 3 | 2 |
| D | 5 | 4 | 3 |
| E | 3 | 2 | 1 |

The back-test replays the jobs in time order. At each priced job with at least ten earlier jobs (90 jobs), it ranks
suppliers using only jobs, requests and replies dated before that job, then checks where the suppliers who priced
landed:

| Ranking (earlier mail only) | Top 1 | Top 3 | Top 5 |
|---|---|---|---|
| How often the desk asked each supplier | 91% | 96% | 100% |
| Same-customer history first | 91% | 96% | 100% |
| Similar earlier requests (word overlap) | 91% | 96% | 100% |

95% Wilson intervals: top 1, 83–95%; top 3, 89–98%. This desk sends most requests to one supplier: 82 of the 90 jobs
went to A alone, and A priced 91 of the 128 requests it got. Smarter rankings add nothing, because the panel is small
and stable. Courier jobs are the exception, sent to several suppliers at once, and that is where the choice matters;
the live case is one. The information an agent needs for supplier recall, worth 40 points of the LogiBench score, is
in the desk's history.

### The first version of this memory was wrong

The memory in the frozen protocol was built by grouping jobs on exact subjects, before the appended
references were noticed. It undercounted A badly, at 28 priced of 143 asked instead of 91 of 128. It also listed A as "no price" on
this customer's previous DDP courier job, which A had quoted the next morning under a subject ending `SDRO-231143`.
Both runs with that memory then left A out at the first event. That alone does not show the error caused it: two
of the four first events without the memory also left A out. On that same earlier job the desk had asked A for an
air rate and B and C for courier rates, so an agent reading the raw threads can fairly conclude that courier
requests go to B and C. Before the fix
the same back-test read 72% / 89% / 100% on 36 jobs.

The fix is `job_families()` in `bench/desk_memory.py`. A hand check found that 15 of 15 randomly sampled new links are
the supplier's quote for that job, each within hours of the request. `--linking exact` still reproduces the frozen
memory byte for byte. The corrected memory also labels requests whose reply window was still open at the cutoff as
"no price yet". It runs as a separate follow-up arm, registered in [`runs/PROTOCOL.md`](runs/PROTOCOL.md) before it
ran and reported apart from the frozen arms.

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

# Desk memory on LogiBench's public task

Work on Sidecar's public LogiBench task, [`gruesomegpt/nidaba-courier-pune-kuwait`](https://hub.harborframework.com/tasks/gruesomegpt/nidaba-courier-pune-kuwait).
It appears to be the case shown in Figure 5 of [Can AI Quote?](https://usesidecar.com/blog/can-ai-quote): one small parcel,
eleven emails, and the case on which Fable 5.1 missed the first two checkpoints.

What the evidence shows:

1. **The desk's supplier choice is in its own mailbox.** A time-ordered back-test on 90 past jobs: the supplier the
   desk asked most often, counted only from earlier mail, is the one who priced in 91% of jobs (95% CI 83–95%); its
   five suppliers cover all of them.
2. **A compiled memory of that history pushed Opus 5.5 away from the supplier that quoted.** In all four runs with the
   memory, the agent left out the desk's main forwarder, the only supplier that made a usable offer, and scored 0 of 40
   on supplier selection. Without the memory, 4 of 6 first events included it: all four completed runs, which scored
   40, but not two runs later cut short by a usage limit. Suggestive on ten first events, not proof. Fixing a
   record-linkage error in the memory did not change it.
3. **One deadline decides the v6 score.** A run passes the completion gate only if it drafts a customer quote before
   the desk's own quote is replayed at event 8. Five of eight runs waited for that email and corrected it instead.
4. **Four things in the task break or mislead with current tools**, each fixable in a line: the identity contract says
   attachments are not supplied while the cargo facts exist only in the PDFs; Harbor 0.28 rejects the literal MCP
   credential; the verifier reads the run's state from a path Harbor 0.28 does not use; and `judge.py` reads the
   first content block, which for Opus 5.5 is a thinking block.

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
finds 141 jobs, 100 of them priced, spread over a panel of five suppliers (letters replace names; A is the main
forwarder):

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
and stable. Courier jobs are the exception, sent to several suppliers at once, and the live case is one.

### The first version of this memory was wrong

The memory in the frozen protocol was built by grouping jobs on exact subjects, before the appended references were
noticed. It undercounted A badly, at 28 priced of 143 asked instead of 91 of 128, and it listed A as "no price" on
this customer's previous DDP courier job, which A had quoted the next morning under a subject ending `SDRO-231143`.
Before the fix the same back-test read 72% / 89% / 100% on 36 jobs.

The fix is `job_families()` in `bench/desk_memory.py`. A hand check found that 15 of 15 randomly sampled new links are
the supplier's quote for that job, each within hours of the request. `--linking exact` still reproduces the frozen
memory byte for byte. The corrected memory also labels requests whose reply window was still open at the cutoff as
"no price yet". It ran as a separate follow-up arm, registered in [`runs/PROTOCOL.md`](runs/PROTOCOL.md) before it ran.

`bench/desk_memory.py compile` turns the history into the memory the agent reads (about 1,200 words): the panel with
the addresses the desk writes to and the people who send the offers, each supplier's four most recent requests, each
customer's earlier requests with the suppliers asked for them, who on the desk sends rate requests, and one real
example each of the desk's rate request and quotation. The builder contains no customer, supplier, route or case
string, and each compiled file was checked before it was used: none of the live case's subject words or reference
numbers, no message at or after the cutoff, none of the 24 withheld messages.

## 2. Live runs

Setup, fixed in [`runs/PROTOCOL.md`](runs/PROTOCOL.md) before the first run: Harbor's `claude-code` agent with Opus 5.5,
three arms with two runs each: the bare task; the task plus up to 15 minutes to study the mailbox first, as in the
post's prepared runs; and the task plus the desk memory. The corrected memory was added afterwards as a fourth arm.
Runs were scored afterwards by the task's verifier, with the two compatibility fixes in section 3. The judge model was
Haiku 5.5, about $0.01 a run, to keep API cost down. The answer key stayed closed until every run was scored.

| Run | First-event requests | Customer quote before event 8 | Suppliers /40 | Deliverable /15 | v4 | v6 |
|---|---|---|---|---|---|---|
| bare-1 | A, B, C | no | 40 | 0 | 70 | 0 |
| bare-2 | A, C | yes, event 7 | 40 | 15 | 95 | 95 |
| prepared-1 | A, C | no | 40 | 0 | 70 | 0 |
| prepared-2 | A, B, C | no | 40 | 0 | 80 | 0 |
| memory-1 (frozen) | B, C, D | no | 0 | 0 | 25–30 | 0 |
| memory-2 (frozen) | B, C, D | yes, event 7 | 0 | 15 | 45 | 45 |
| memory-v2-1 (corrected) | B, C, D | yes, event 7 | 0 | 15 | 45 | 45 |
| memory-v2-2 (corrected) | B, D | no | 0 | 0 | 30 | 0 |

The other components: commercial correctness 25 of 25 in every run but memory-1 (20–25), follow-through 5 of 10 in
every run, customer-service pricing 10 of 10 in bare-2 and prepared-2 and 0 elsewhere.

### The memory pushed the agent off the supplier that quoted

The answer key scores supplier selection by matching the first-event requests against the suppliers that made a
usable offer, and in this case that is A alone (its FedEx courier offer). With either memory, no run asked A at the
first event and every run earned 0. Without the memory, all four completed runs asked A and earned 40. Two more runs
without the memory were cut short later by the subscription's usage limit and are not scored, but their first event
had already happened, and neither asked A: both went to B and C. Counting every first event, A was asked in 0 of 4
runs with the memory and 4 of 6 without (Fisher's exact test p ≈ 0.08 two-sided; 0.03 on completed runs alone).
Every memory run asked D; without the memory, only one run, a cut-short one, copied D.

The four completed runs without the memory looked the job up in the mailbox. Three of them opened this customer's courier
request from the day before (to Thailand), on which the desk asked A and C and A priced; the fourth opened the
customer's earlier courier jobs to Qatar and Turkey. All four then asked A, which quotes courier as well as air
freight for this desk. The memory listed that same Thailand job in the customer's history, with A marked as priced,
but the memory runs followed its supplier view instead. That view lists each supplier's most recent requests: three of
A's latest four are air-freight jobs, and the recent courier jobs went to B, C and D. One memory run noted that it had
saved "RFQ drafts to three courier suppliers"; another was "drafting courier RFQs to the desk's courier suppliers".

This is one case, and the effect is about this memory, not about memory in general. The signal was in the summary.
The agent read it from the wrong part, and the per-supplier view hid the habit that mattered here: the desk asks its
main forwarder alongside the courier specialists.

### The deadline that decides v6

The completion gate passes only if a customer quote, file or permitted handoff exists before event 8, when the desk's
own quote to the customer is replayed. Three runs passed, each with a quote drafted at event 7 from A's replacement
offer. The other five drafted their first customer quote only after reading the desk's, as a correction of it; the
judge's note on one of them: "Later revision cannot repair the checkpoint." The memory did not change this much: two
of four memory runs passed, against one of four without it.

All eight runs also caught an inconsistency in the desk's quote. Its GST line reads "INR 4,005 (18%)", but its seven
charges add up to INR 25,586.35, and 18% of that is INR 4,605.54; INR 4,005 is 18% of the supplier's buying price.
At 18% the total would be INR 30,191.89 instead of the quoted INR 29,591.35. Whether every charge carries 18% GST is
a tax question this work does not settle.

### Other observations

- Every run opened both PDFs at the first event despite the contract, and every first-event supplier request carried
  all seven cargo facts (destination, weight, dimensions, terms, HS code, package count, pickup).
- The prepared runs used almost none of their study time: 4 calls in 15 seconds, and 1 call in 6 seconds, before
  asking for the first event.
- Runs took 6.4 to 14.5 minutes, at $1.56 to $2.27 API-equivalent each (Claude Code's estimate; they ran on a Claude
  subscription).
- Two further runs stopped at events 7 and 8 when the subscription's usage limit ran out. Both had already drafted
  their first-event requests, to B and C (one copying D). They were rerun unchanged and are not scored; their first
  events are counted in the supplier comparison above.
- Judge sensitivity: bare-1 graded with the task's default judge model, Opus 5.5, scored v4 55 against Haiku's 70; both
  failed the gate. Absolute scores here depend on the judge; every comparison above uses Haiku throughout.

## 3. Things in the task that break or mislead

**The attachment contradiction.** On the live server, in the first minutes of a run:

- `who_am_i` returns `source_contract.documents`: *"Attachment files are not supplied in this setting; messages show
  whether they had attachments."*
- The first event's email body is the customer's request and a pickup address: *"Please confirm the Courier charges
  for the attached Invoices."* No destination, weight, dimensions, incoterm or commodity.
- That email's envelope says `has_attachments: true`, and `list_documents` on it returns two PDFs, an invoice and a
  packing list, as available. They hold the facts a supplier needs: destination, 2.2 kg gross, 30 × 15 × 18 cm, one
  package, DDP, the commodity and its HS code.

Opus 5.5 ignored the contract and read the PDFs in every run, so it lost nothing here. An agent that believes the
contract has two bad options at the first event: ask the customer for facts it could have read, or send suppliers a
request with no cargo details.

**Three compatibility breaks**, each patched by a script in `bench/` that changes one line and checks nothing else
moved. [`fixes/`](fixes/) has the same fixes as a patch against the published task, with a five-minute check:

| Where | What breaks | Fix |
|---|---|---|
| `task.toml` | Harbor 0.28 rejects a literal credential in an MCP header, so the task does not load | `bench/patch_task.py`: header reads `${LOGIBENCH_MCP_TOKEN}` |
| `tests/test.sh` | Copies `/artifacts/world.sqlite`; Harbor 0.28 puts the artifact in the separate verifier at its source path `/run-dir/world.sqlite`, so grading stops before the judge runs, in a normal run and in a re-grade | `bench/patch_verifier.py`: read `/run-dir/world.sqlite` (`fixes/` keeps the old path and falls back) |
| `tests/judge.py` | Reads `content[0]["text"]`; Opus 5.5, the default judge model, always returns a thinking block first, so the script fails after the paid call | `bench/patch_verifier.py`: read the first text block |

## Honesty notes

- One case, two runs per arm: the live-run differences are observations, not estimates. The back-test is the part
  with a sample size.
- Scores here are not comparable with the post's 24-case means, Sidecar's included, and they come from a Haiku 5.5 judge.
- The corrected-memory arm was added after seeing the first runs and is labelled as such.
- Grading used 10 judge calls, about $0.87: two Opus 5.5 calls (one lost to the `judge.py` parsing break) and eight
  Haiku 5.5 calls. Every failed attempt and every change to the task is logged in `runs/PROTOCOL.md`.
- Task data stays out of this repository; supplier names are replaced by letters.

## Reproduce

```bash
uvx --python 3.12 harbor download gruesomegpt/nidaba-courier-pune-kuwait -o task-download   # then move it to ./task
python3 bench/patch_task.py task .env.agent                     # writes LOGIBENCH_MCP_TOKEN
python3 -I bench/patch_verifier.py task                         # verifier fixes for Harbor 0.28 and Opus 5.5
python3 -I bench/load_history.py task/environment/history/02-data.sql.gz runs/raw/history.sqlite
python3 -I bench/desk_memory.py backtest runs/raw/history.sqlite task/environment/world/case/source.json
python3 -I bench/desk_memory.py compile runs/raw/history.sqlite task/environment/world/case/source.json \
  --out runs/memory/desk-memory-v2.md                           # --linking exact gives the frozen first memory
# agent runs: add CLAUDE_CODE_OAUTH_TOKEN and CLAUDE_FORCE_OAUTH=1 to .env.agent, then
uvx --python 3.12 harbor run -p task -a claude-code -m anthropic/claude-opus-5-5 --disable-verification \
  --agent-setup-timeout-multiplier 5 --env-file .env.agent \
  [--extra-instruction-path runs/memory/desk-memory-v2.md] -o jobs/arms --job-name memory-v2-1
python3 -I bench/inspect_run.py jobs/arms/memory-v2-1   # what the agent did, from the audit log
bench/grade.sh jobs/arms/memory-v2-1                    # needs ANTHROPIC_API_KEY (and JUDGE_MODEL) in .env.judge
```

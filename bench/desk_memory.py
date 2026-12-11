"""Desk memory for a freight-forwarding desk, compiled from its own mailbox history.

Everything here is generic: no customer, supplier, route or case string appears in the code.
It reads the de-identified history a LogiBench task ships, applies the same visibility rule the
task's mailbox server applies before the first event (tenant, environment, mailbox grants,
date before the cutoff, not deleted, not a draft, not a withheld case message), and then:

  jobs      finds past quoting jobs: a customer's request, the desk's requests to suppliers
            under the same subject, and the suppliers' replies (priced or not);
  backtest  replays those jobs in time order: at each request it ranks suppliers using only
            mail dated before that request and scores the ranking against who later priced;
  compile   writes the desk memory the agent gets: per customer, who the desk asked and who
            priced; per supplier, contacts, lanes and reply habits.

Usage:
  python3 -I bench/desk_memory.py backtest DB SOURCE_JSON [--out runs/backtest.json]
  python3 -I bench/desk_memory.py compile  DB SOURCE_JSON --out runs/memory/desk-memory.md
DB is a SQLite copy of the task's history dump (bench/load_history.py builds it).
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import json
import math
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------- loading

FIELDS = ("id", "rfc_message_id", "thread_id", "subject", "snippet", "from_email", "from_name",
          "to_emails", "cc_emails", "date", "grant_id", "has_attachments", "body_plain")


@dataclasses.dataclass
class Mail:
    id: str
    rfc: str
    thread: str
    subject: str
    snippet: str
    sender: str
    sender_name: str
    to: list[str]
    cc: list[str]
    names: dict[str, str]
    date: datetime
    has_attachments: bool
    body: str


def _addresses(raw: str | None) -> tuple[list[str], dict[str, str]]:
    try:
        items = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return [], {}
    emails, names = [], {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and item.get("email"):
            email = item["email"].strip().lower()
            emails.append(email)
            if item.get("name"):
                names[email] = item["name"].strip().strip("'\"")
    return emails, names


def load_visible(db_path: str, source: dict, as_of: datetime | None = None) -> list[Mail]:
    """History the agent can read at `as_of` (default: the task cutoff), one copy per message."""
    cutoff = as_of or datetime.fromisoformat(source["cutoff"]).replace(tzinfo=None)
    withheld_ids = set(source.get("withheld_email_ids", []))
    withheld_rfc = set(source.get("withheld_rfc_message_ids", []))
    grants = set(source["grant_ids"])
    db = sqlite3.connect(db_path)
    rows = db.execute(
        f"SELECT {', '.join(FIELDS)} FROM emails WHERE tenant_id = ? AND environment = ? "
        "AND (is_draft IS NULL OR is_draft NOT IN ('t', 'true', '1')) "
        "AND (deleted_at IS NULL OR deleted_at = '')",
        (source["tenant_id"], source["environment"])).fetchall()
    mails, seen = [], set()
    for row in sorted(rows, key=lambda r: (r[9], r[0])):
        record = dict(zip(FIELDS, row))
        date = datetime.fromisoformat(record["date"][:19])
        if date >= cutoff or record["grant_id"] not in grants:
            continue
        if record["id"] in withheld_ids or (record["rfc_message_id"] or "") in withheld_rfc:
            continue
        key = record["rfc_message_id"] or record["id"]
        if key in seen:  # the same message copied into several staff mailboxes
            continue
        seen.add(key)
        to, to_names = _addresses(record["to_emails"])
        cc, cc_names = _addresses(record["cc_emails"])
        mails.append(Mail(
            id=record["id"], rfc=record["rfc_message_id"] or "", thread=record["thread_id"] or "",
            subject=record["subject"] or "", snippet=record["snippet"] or "",
            sender=(record["from_email"] or "").strip().lower(),
            sender_name=(record["from_name"] or "").strip().strip("'\""),
            to=to, cc=cc, names={**cc_names, **to_names}, date=date,
            has_attachments=str(record["has_attachments"]).lower() in ("t", "true", "1"),
            body=record["body_plain"] or ""))
    return mails


# ---------------------------------------------------------------- parties

def domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower() if "@" in email else ""


def org(email: str) -> str:
    """Organisation key: the registrable part of the sender's domain."""
    parts = domain(email).split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else domain(email)


def desk_org(source: dict, mails: list[Mail]) -> str:
    """The forwarder's own organisation: the domain that appears in the most mailbox grants' mail."""
    counts = collections.Counter(org(m.sender) for m in mails)
    for m in mails:
        counts.update(org(x) for x in m.to + m.cc)
    return counts.most_common(1)[0][0]


# ---------------------------------------------------------------- subjects and prices

_PREFIX = re.compile(r"^\s*((re|fw|fwd|aw|tr|sv|vs)\s*(\[\d+\])?\s*:\s*)+", re.I)


def subject_key(subject: str) -> str:
    text = _PREFIX.sub("", subject or "")
    return re.sub(r"\s+", " ", text).strip().lower()


def same_job(a: str, b: str, min_root: int = 15) -> bool:
    """Two subjects name one job when they match or one is the other plus a suffix after a separator
    ("subject" and "subject || SRN-123"); "rate request for air" and "rate request for air export" do not."""
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return (len(short) >= min_root and long.startswith(short)
            and not long[len(short)].isalnum())


def job_families(mails: list[Mail], min_root: int = 15,
                 window: timedelta = timedelta(days=14)) -> dict[str, list[Mail]]:
    """Mails grouped into jobs by subject. Suppliers and the desk append their own references to a
    subject ("… || SRN-YE405…", "… SDRO-231143", "… //AWB NO:176-…"), so a subject that extends another
    after a separator joins it when the two started within `window` of each other. Keyed by the
    shortest subject in the group."""
    by_key: dict[str, list[Mail]] = collections.defaultdict(list)
    for m in mails:
        key = subject_key(m.subject)
        if len(key) >= 6:
            by_key[key].append(m)
    first = {k: min(m.date for m in v) for k, v in by_key.items()}
    parent = {k: k for k in by_key}

    def find(k: str) -> str:
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    keys = sorted(by_key, key=lambda k: (len(k), k))
    for i, short in enumerate(keys):
        if len(short) < min_root:
            continue
        for long in keys[i + 1:]:
            if (long.startswith(short) and not long[len(short)].isalnum()
                    and abs(first[long] - first[short]) <= window):
                a, b = find(short), find(long)
                if a != b:
                    root, child = sorted((a, b), key=lambda k: (len(k), k))
                    parent[child] = root
    families: dict[str, list[Mail]] = collections.defaultdict(list)
    for key, group in by_key.items():
        families[find(key)].extend(group)
    return families


def subject_families(mails: list[Mail], min_root: int = 15) -> dict[str, list[Mail]]:
    """Mails grouped by normalised subject; a subject that extends a shorter one already seen
    (a ticket number appended, say) joins that shorter subject's family."""
    keys = sorted({subject_key(m.subject) for m in mails}, key=lambda k: (len(k), k))
    root: dict[str, str] = {}
    roots: list[str] = []
    for key in keys:
        parent = next((r for r in roots if len(r) >= min_root and key.startswith(r)), None)
        root[key] = parent or key
        if parent is None:
            roots.append(key)
    families: dict[str, list[Mail]] = collections.defaultdict(list)
    for m in mails:
        key = root[subject_key(m.subject)]
        if len(key) >= 6:
            families[key].append(m)
    return families


_CURRENCY = r"(?:inr|rs\.?|₹|usd|us\$|\$|eur|€|gbp|£|aed|sar|kwd|qar|omr|bhd|sgd|cny|rmb|jpy|thb|myr)"
_AMOUNT = r"\d{1,3}(?:[,\s]\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
PRICE = re.compile(rf"(?:{_CURRENCY}\s*[:\-]?\s*(?:{_AMOUNT}))|(?:(?:{_AMOUNT})\s*/?-?\s*{_CURRENCY}\b)"
                   r"|(?:\b\d[\d,]*(?:\.\d+)?\s*(?:/-)?\s*(?:/|per)\s*(?:kg|kgs|cbm|container|cntr|shipment|awb)\b)", re.I)
DECLINE = re.compile(r"\b(regret|unable to (?:quote|offer|assist|handle)|not able to (?:quote|offer)"
                     r"|cannot (?:quote|offer)|can't (?:quote|offer)|no service|not serviceable"
                     r"|we do not (?:handle|serve)|not possible)\b", re.I)


def quoted_text_start(body: str) -> int:
    """Where the quoted earlier message starts in a reply, so prices in the quote are ignored."""
    markers = [re.search(p, body, re.I | re.M) for p in (
        r"^\s*-{2,}\s*original message", r"^\s*from:\s.+$\s*^\s*sent:", r"^\s*on .{5,80} wrote:\s*$",
        r"^\s*from:\s.+@", r"^_{5,}")]
    starts = [m.start() for m in markers if m]
    return min(starts) if starts else len(body)


def own_text(mail: Mail) -> str:
    body = mail.body or ""
    return mail.subject + "\n" + body[:quoted_text_start(body)]


# Offers often come as an attachment: "Please find attached rates for BOM-DMM".
OFFER = re.compile(r"\b(?:(?:find|see|enclosed|attached|attaching)\s+(?:\w+\s+){0,3}?(?:rates?|quote|quotation|offer|tariff)\b"
                   r"|(?:rates?|quote|quotation|offer|tariff)\s+(?:is\s+|are\s+)?(?:attached|enclosed))", re.I)


def is_priced(mail: Mail) -> bool:
    """A usable offer: a price in the sender's own words, or rates sent as an attachment."""
    body = own_text(mail)[len(mail.subject) + 1:]
    if DECLINE.search(body[:600]):
        return False
    return bool(PRICE.search(body)) or (bool(OFFER.search(body)) and mail.has_attachments) or bool(
        OFFER.search(body) and PRICE.search(mail.subject))


# ---------------------------------------------------------------- jobs

# A request for rates names something about price; "kindly advise if the consignee approved" does not.
_ASK = r"(?:please|pls|plz|kindly|request(?:ing)? you to|can you|could you)"
_PRICE_NOUN = r"(?:rate|rates|price|prices|pricing|quote|quotation|offer|charges|tariff|cost|freight)"
REQUEST = re.compile(
    rf"\b(?:{_ASK}\s+(?:\w+\s+){{0,2}}?(?:quote|advise|share|provide|send|offer|give|revert with)\s+"
    rf"(?:[\w/&-]+\s+){{0,5}}?{_PRICE_NOUN}\b"
    rf"|{_ASK}\s+quote\b|quote us\b|your best (?:air |sea |ocean |courier )?(?:rate|rates|price|offer|quote)"
    r"|rate request|rates? req\b|request for (?:quotation|quote|rates?)|\brfq\b"
    r"|(?:awaiting|waiting for|await) (?:for )?(?:your |the )?(?:best )?(?:rates?|quote|quotation|offer))", re.I)


def is_rate_request(mail: Mail) -> bool:
    """The desk asks for a price in its own words: a customer's "Request for Quotation" subject
    on the desk's reply to that customer does not count, and a mail that already gives a price is a quote."""
    body = own_text(mail)[len(mail.subject) + 1:]
    return bool(REQUEST.search(body)) and not PRICE.search(body)


@dataclasses.dataclass
class Job:
    key: str
    first: Mail                          # first mail under the subject (the customer's, if they started it)
    rfq: Mail                            # the desk's first request for rates
    customer: str                        # outside party the job is for, "" when the thread does not show one
    handler: str
    asked: dict[str, list[str]]          # supplier org -> addresses the desk asked
    asked_at: dict[str, datetime]
    replies: dict[str, list[Mail]]
    priced: dict[str, Mail]              # supplier org -> first priced reply
    quotes: list[Mail]                   # desk -> customer mails with a price
    keys: frozenset = frozenset()        # every subject grouped into this job

    @property
    def date(self) -> datetime:
        return self.rfq.date

    @property
    def text(self) -> str:
        """What the desk knew when it chose suppliers: the subject plus the request's own text."""
        source = self.first if self.customer and org(self.first.sender) == self.customer else self.rfq
        return source.subject + " " + re.sub(r"\s+", " ", own_text(source))[:1500]


def extract_jobs(mails: list[Mail], desk: str, offer_window: timedelta = timedelta(days=7),
                 linking: str = "family") -> list[Job]:
    """linking="family" groups subjects with appended references into one job (job_families);
    linking="exact" is the exact-subject grouping the frozen first memory was built with."""
    if linking == "family":
        families = job_families(mails)
    else:
        families = collections.defaultdict(list)
        for m in mails:
            key = subject_key(m.subject)
            if len(key) >= 6:
                families[key].append(m)
    jobs = []
    for key, thread in families.items():
        thread.sort(key=lambda m: m.date)
        asked: dict[str, list[str]] = collections.defaultdict(list)
        asked_at: dict[str, datetime] = {}
        rfq, handler = None, ""
        for m in thread:
            if org(m.sender) != desk or not is_rate_request(m):
                continue
            targets = [x for x in m.to if org(x) not in (desk, "")]
            if not targets:
                continue
            rfq = rfq or m
            handler = handler or m.sender
            for x in targets:
                o = org(x)
                if x not in asked[o]:
                    asked[o].append(x)
                asked_at.setdefault(o, m.date)
        if not rfq:
            continue
        first = thread[0]
        customer = ""
        if org(first.sender) not in (desk, "") and org(first.sender) not in asked:
            customer = org(first.sender)
        replies: dict[str, list[Mail]] = collections.defaultdict(list)
        priced: dict[str, Mail] = {}
        quotes: list[Mail] = []
        for m in thread:
            o = org(m.sender)
            if o in asked and asked_at[o] < m.date <= asked_at[o] + offer_window:
                replies[o].append(m)
                if o not in priced and is_priced(m):
                    priced[o] = m
            elif o == desk and is_priced(m):
                if any(org(x) not in asked and org(x) != desk for x in m.to):
                    quotes.append(m)
                    customer = customer or next(org(x) for x in m.to if org(x) not in asked and org(x) != desk)
        jobs.append(Job(key, first, rfq, customer, handler, dict(asked), asked_at, dict(replies), priced, quotes,
                        frozenset(subject_key(m.subject) for m in thread)))
    jobs.sort(key=lambda j: j.date)
    return jobs


# ---------------------------------------------------------------- ranking (only uses the past)

_WORD = re.compile(r"[a-z][a-z]{2,}")
_STOP = set("""the and for with from this that your our you are was were will have has had please
kindly dear sir madam team regards thanks thank best quote quotation rate rates request required
need urgent enquiry inquiry charges charge cost price pricing details below attached find share
shipment cargo""".split())


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP}


class Ranker:
    """Ranks supplier organisations for a new request from the jobs that ended before it.

    score = customer history  (jobs for the same customer that asked / got a price from the supplier)
          + similar requests  (word overlap with earlier requests from any customer)
          + a small popularity prior.
    """

    def __init__(self, past: list[Job]):
        self.past = past
        self.df = collections.Counter(w for j in past for w in words(j.text))

    def _sim(self, a: set[str], b: set[str]) -> float:
        n = len(self.past) + 1
        weight = lambda w: math.log(n / (1 + self.df[w])) + 1
        shared = sum(weight(w) for w in a & b)
        norm = math.sqrt(sum(weight(w) for w in a) * sum(weight(w) for w in b)) or 1
        return shared / norm

    def rank(self, customer: str, text: str, mode: str = "memory") -> list[tuple[str, float]]:
        scores: dict[str, float] = collections.defaultdict(float)
        query = words(text)
        for j in self.past:
            same = j.customer == customer
            sim = self._sim(query, words(j.text)) if mode in ("memory", "similar") else 0.0
            for s in j.asked:
                got_price = s in j.priced
                if mode == "popular":
                    scores[s] += 1 + got_price
                elif mode == "customer":
                    scores[s] += (3 + 3 * got_price) * same + 0.01
                elif mode == "similar":
                    scores[s] += sim * (1 + got_price)
                else:  # memory
                    scores[s] += (3 + 3 * got_price) * same + 2 * sim * (1 + got_price) + 0.05
        return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def backtest(jobs: list[Job], ks=(1, 3, 5), min_history: int = 10) -> dict:
    modes = ("popular", "customer", "similar", "memory")
    results = {m: collections.defaultdict(list) for m in modes}
    evaluated = []
    for i, job in enumerate(jobs):
        past = [j for j in jobs[:i] if j.date < job.date]
        # A past job's replies only count if they arrived before this request.
        visible = []
        for j in past:
            asked = {s: a for s, a in j.asked.items() if j.asked_at[s] < job.date}
            if not asked:
                continue
            priced = {s: m for s, m in j.priced.items() if s in asked and m.date < job.date}
            visible.append(dataclasses.replace(j, asked=asked, priced=priced))
        if len(visible) < min_history or not job.priced:
            continue
        ranker = Ranker(visible)
        truth_priced, truth_asked = set(job.priced), set(job.asked)
        evaluated.append({"date": job.date.isoformat(), "n_asked": len(truth_asked),
                          "n_priced": len(truth_priced),
                          "repeat_customer": bool(job.customer) and any(j.customer == job.customer for j in visible)})
        for mode in modes:
            ranked = [s for s, _ in ranker.rank(job.customer, job.text, mode)]
            for k in ks:
                results[mode][f"priced_recall@{k}"].append(len(truth_priced & set(ranked[:k])) / len(truth_priced))
                results[mode][f"asked_recall@{k}"].append(len(truth_asked & set(ranked[:k])) / len(truth_asked))
            k = len(truth_asked)
            results[mode]["priced_recall@n_asked"].append(len(truth_priced & set(ranked[:k])) / len(truth_priced))
    summary = {m: {name: round(sum(v) / len(v), 3) for name, v in metrics.items()} for m, metrics in results.items()}
    return {"n_jobs_total": len(jobs), "n_evaluated": len(evaluated), "summary": summary,
            "repeat_customer_share": round(sum(e["repeat_customer"] for e in evaluated) / max(1, len(evaluated)), 3),
            "jobs": evaluated}


# ---------------------------------------------------------------- the memory the agent reads

_REQUEST_SUBJECT = re.compile(r"\b(quote|quotation|rates?|charges|rfq|enquiry|inquiry|price|pricing|cost|freight)\b", re.I)


def customer_requests(mails: list[Mail], desk: str, suppliers: set[str]) -> dict[str, list[tuple[str, list[Mail]]]]:
    """Threads an outside party opened by asking the desk for a price, grouped by that party."""
    families: dict[str, list[Mail]] = collections.defaultdict(list)
    for m in mails:
        families[subject_key(m.subject)].append(m)
    found: dict[str, list[tuple[str, list[Mail]]]] = collections.defaultdict(list)
    for key, thread in families.items():
        thread.sort(key=lambda m: m.date)
        first = thread[0]
        who = org(first.sender)
        if who in ("", desk) or who in suppliers or not any(org(x) == desk for x in first.to + first.cc):
            continue
        body = own_text(first)[len(first.subject) + 1:]
        if _REQUEST_SUBJECT.search(first.subject) or REQUEST.search(body):
            found[who].append((key, thread))
    return found


def _short(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _day(d: datetime) -> str:
    return d.strftime("%Y-%m-%d")


def render_memory(mails: list[Mail], jobs: list[Job], desk: str, max_customers: int = 40,
                  max_requests: int = 25, open_window: bool = True,
                  offer_window: timedelta = timedelta(days=7)) -> str:
    """open_window=True labels a request whose reply window was still open when the history ends
    "no price yet" instead of "no price"; False keeps the frozen first memory's labels."""
    start, end = min(m.date for m in mails), max(m.date for m in mails)
    panel = collections.Counter(s for j in jobs for s in j.asked)
    lines = [
        "## Desk memory",
        "",
        f"Compiled before this run from the company's own mailbox history: {len(mails)} distinct messages "
        f"dated {_day(start)} to {_day(end)}, the same history the mail tools show before the first event. "
        "A job below is a subject under which the desk asked an outside company for rates. "
        "Use it the way you would use a colleague's notes, and check details in the mailbox when they matter.",
        "",
        "### Suppliers this desk asks for rates",
        "",
        "| Supplier | Jobs asked | Replied | Priced | Last asked | Desk writes to | Priced replies came from |",
        "|---|---|---|---|---|---|---|",
    ]
    for supplier, n in panel.most_common():
        mine = [j for j in jobs if supplier in j.asked]
        replied = sum(supplier in j.replies for j in mine)
        priced = [j for j in mine if supplier in j.priced]
        to = collections.Counter(a for j in mine for a in j.asked[supplier]).most_common(3)
        offer_from = collections.Counter(j.priced[supplier].sender for j in priced).most_common(3)
        lines.append(f"| {supplier} | {n} | {replied} | {len(priced)} | {_day(max(j.asked_at[supplier] for j in mine))} "
                     f"| {', '.join(a for a, _ in to)} | {', '.join(a for a, _ in offer_from) or '—'} |")
    def outcome(job: Job, supplier: str) -> str:
        if supplier in job.priced:
            return "priced"
        if open_window and job.asked_at[supplier] + offer_window > end:
            return "no price yet"
        return "no price"

    lines += ["", "Recent requests per supplier (date, subject, priced or not):", ""]
    for supplier, _ in panel.most_common():
        mine = sorted((j for j in jobs if supplier in j.asked), key=lambda j: j.date)[-4:]
        items = "; ".join(f"{_day(j.date)} \"{_short(j.rfq.subject, 70)}\" ({outcome(j, supplier)})"
                          for j in reversed(mine))
        lines.append(f"- {supplier}: {items}")

    requests = customer_requests(mails, desk, set(panel))
    ranked = sorted(requests.items(), key=lambda kv: (-len(kv[1]), -max(t[0].date.timestamp() for _, t in kv[1])))
    lines += ["", f"### Customers who asked this desk for prices ({len(requests)} companies)", ""]
    for customer, threads in ranked[:max_customers]:
        contacts = collections.Counter(t[0].sender for _, t in threads).most_common(4)
        handlers = collections.Counter(m.sender for _, t in threads for m in t if org(m.sender) == desk).most_common(2)
        linked_by = {k: [j for j in jobs if k in j.keys or same_job(k, j.key)] for k, _ in threads}
        linked = list({id(j): j for js in linked_by.values() for j in js}.values())
        lines.append(f"- **{customer}**: {len(threads)} request(s); contacts {', '.join(a for a, _ in contacts)}; "
                     f"desk replies from {', '.join(a for a, _ in handlers) or 'none seen'}")
        if linked:
            asked = collections.Counter(s for j in linked for s in j.asked)
            priced = collections.Counter(s for j in linked for s in j.priced)
            lines.append("  - suppliers the desk asked for this customer's requests: " + ", ".join(
                f"{s} (asked {n}, priced {priced[s]})" for s, n in asked.most_common()))
        for key, t in sorted(threads, key=lambda kt: kt[1][0].date, reverse=True)[:max_requests]:
            asked_here: dict[str, str] = {}
            rank = {"no price": 0, "no price yet": 1, "priced": 2}
            for job in linked_by[key]:
                for supplier in job.asked:
                    now = outcome(job, supplier)
                    if rank[now] > rank.get(asked_here.get(supplier, ""), -1):
                        asked_here[supplier] = now
            asked = ""
            if asked_here:
                asked = " → desk asked " + ", ".join(f"{s} ({how})" for s, how in asked_here.items())
            lines.append(f"  - {_day(t[0].date)} from {t[0].sender}: \"{_short(t[0].subject, 80)}\"{asked}")

    handlers = collections.Counter(j.handler for j in jobs if j.handler)
    lines += ["", "### Who on the desk sends requests for rates", "",
              ", ".join(f"{h} ({n})" for h, n in handlers.most_common(8)), ""]

    multi = [j for j in jobs if len(j.asked) >= 2]
    example = (multi or jobs)[-1]
    lines += ["### How the desk words a request for rates (latest example)", "",
              f"Subject: {_short(example.rfq.subject, 120)}", "",
              "> " + _short(own_text(example.rfq)[len(example.rfq.subject) + 1:], 900), ""]
    quotes = [q for j in jobs for q in j.quotes if PRICE.search(own_text(q)[len(q.subject) + 1:])]
    if quotes:
        q = max(quotes, key=lambda m: m.date)
        lines += ["### How the desk words a quotation to a customer (latest example)", "",
                  f"Subject: {_short(q.subject, 120)}", "",
                  "> " + _short(own_text(q)[len(q.subject) + 1:], 900), ""]
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- CLI

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["jobs", "backtest", "compile"])
    parser.add_argument("db")
    parser.add_argument("source")
    parser.add_argument("--out")
    parser.add_argument("--linking", choices=["family", "exact"], default="family",
                        help="exact reproduces the frozen first memory (v1) and back-test v3")
    args = parser.parse_args()
    source = json.loads(Path(args.source).read_text())
    mails = load_visible(args.db, source)
    desk = desk_org(source, mails)
    jobs = extract_jobs(mails, desk, linking=args.linking)
    if args.command == "jobs":
        print(f"visible mails {len(mails)}; desk org {desk}; jobs {len(jobs)}; "
              f"with a priced reply {sum(bool(j.priced) for j in jobs)}")
        sizes = collections.Counter(len(j.asked) for j in jobs)
        print("suppliers asked per job:", sorted(sizes.items()))
        print("customers:", len({j.customer for j in jobs}), "suppliers:", len({s for j in jobs for s in j.asked}))
        return
    if args.command == "backtest":
        report = backtest(jobs)
        text = json.dumps(report, indent=2)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(text)
        print(json.dumps({k: v for k, v in report.items() if k != "jobs"}, indent=2))
        return
    text = render_memory(mails, jobs, desk, open_window=args.linking == "family")
    if not args.out:
        print(text)
        return
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text)
    print(f"wrote {args.out}: {len(text.split())} words, {len(text)} characters")


if __name__ == "__main__":
    main()

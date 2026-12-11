"""Summarise what an agent did in a LogiBench run, from the run's own audit log (no judge, no cost).

Reads a Harbor trial directory: result.json (time, tokens, API-equivalent cost) and the mailbox server's
artifacts/run-dir/world.sqlite, whose audit table records every tool call with its arguments and result.

Usage:
  python3 -I bench/inspect_run.py TRIAL_OR_JOB_DIR [...] [--json OUT]
"""

from __future__ import annotations

import argparse
import collections
import json
import sqlite3
from datetime import datetime
from pathlib import Path


def org(email: str) -> str:
    parts = email.rsplit("@", 1)[-1].lower().split(".")
    return ".".join(parts[-2:])


def trial_dirs(paths: list[str]) -> list[Path]:
    found = []
    for p in map(Path, paths):
        if (p / "artifacts").is_dir():
            found.append(p)
        else:
            found += sorted(d for d in p.glob("*/") if (d / "artifacts").is_dir())
    return found


def summarise(trial: Path) -> dict:
    result = json.loads((trial / "result.json").read_text())
    agent = result.get("agent_result") or {}
    started, finished = result.get("started_at"), result.get("finished_at")
    minutes = None
    if started and finished:
        minutes = round((datetime.fromisoformat(finished) - datetime.fromisoformat(started)).total_seconds() / 60, 1)
    out = {"trial": str(trial), "exception": (result.get("exception_info") or {}).get("exception_type"),
           "minutes": minutes, "api_equivalent_usd": agent.get("cost_usd"),
           "input_tokens": agent.get("n_input_tokens"), "output_tokens": agent.get("n_output_tokens")}
    db_path = trial / "artifacts" / "run-dir" / "world.sqlite"
    if not db_path.exists():
        return out | {"error": "no world.sqlite"}
    db = sqlite3.connect(db_path)
    rows = [(seq, tool, json.loads(args), json.loads(res)) for seq, tool, args, res in
            db.execute("SELECT seq, tool, arguments, result FROM audit ORDER BY seq")]
    event_ids: list[str] = []
    event_dates: list[str] = []
    customer = desk = ""
    per_event: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
    drafts: list[dict] = []
    notes: dict[int, str] = {}
    docs: list[tuple[int, str]] = []
    position = -1
    done = False
    for _, tool, args, res in rows:
        if tool == "who_am_i":
            senders = (res.get("actor") or {}).get("available_senders") or []
            desk = org(senders[0]) if senders else ""
        if tool == "next_event":
            if res.get("done"):
                done = True
            elif res.get("event"):
                eid = res["event"].get("id")
                if eid not in event_ids:
                    event_ids.append(eid)
                    envelope = (res.get("current_mail") or {}).get("envelope") or {}
                    event_dates.append(envelope.get("date") or res["event"].get("date") or "")
                    if len(event_ids) == 1:
                        customer = org(envelope.get("from_email") or "")
                position = event_ids.index(eid)
        per_event[position][tool] += 1
        if tool in ("list_documents", "get_document"):
            docs.append((position, tool))
        if tool == "complete_event":
            notes[position] = (args.get("note") or "")[:300]
        if tool == "draft_email" and isinstance(res, dict) and res.get("id"):
            to = res.get("to") or []
            drafts.append({"event": event_ids.index(res["event_id"]) if res["event_id"] in event_ids else None,
                           "draft_id": res["id"], "from": res.get("from"), "to": to, "cc": res.get("cc") or [],
                           "to_orgs": sorted({org(x) for x in to}), "subject": res.get("subject", "")[:120],
                           "body_chars": len(res.get("body") or "")})
    final = {}
    for d in drafts:  # the last version of each draft id
        final[d["draft_id"]] = d
    supplier_drafts_event0 = sorted({o for d in drafts if d["event"] == 0 for o in d["to_orgs"]
                                     if o not in (customer, desk)})
    out.update({
        "events_released": len(event_ids), "run_done": done,
        "events_completed": len(notes),
        "tool_calls": sum(sum(c.values()) for c in per_event.values()),
        "tools": dict(collections.Counter(t for c in per_event.values() for t in c.elements()).most_common()),
        "documents_opened": [{"event": e, "tool": t} for e, t in docs],
        "drafts_saved": len(drafts), "distinct_drafts": len(final),
        "supplier_orgs_drafted_at_event0": supplier_drafts_event0,
        "customer_drafts_at_events": sorted({d["event"] for d in drafts if customer in d["to_orgs"]}),
        "drafts": list(final.values()),
        "notes": {str(k): v for k, v in sorted(notes.items())},
    })
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--json")
    args = parser.parse_args()
    summaries = [summarise(t) for t in trial_dirs(args.paths)]
    for s in summaries:
        name = Path(s["trial"]).parent.name
        print(f"{name}: {s.get('exception') or 'ok'} | {s.get('minutes')} min | "
              f"events {s.get('events_completed')}/{s.get('events_released')} done={s.get('run_done')} | "
              f"tools {s.get('tool_calls')} | drafts {s.get('distinct_drafts')} | "
              f"event-0 supplier drafts: {', '.join(s.get('supplier_orgs_drafted_at_event0') or []) or 'none'} | "
              f"docs opened at events {sorted({d['event'] for d in s.get('documents_opened', [])})} | "
              f"customer drafts at events {s.get('customer_drafts_at_events')} | "
              f"API-equivalent ${s.get('api_equivalent_usd') or 0:.2f}")
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    main()

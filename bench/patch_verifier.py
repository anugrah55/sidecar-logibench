"""Make the task's verifier run under Harbor 0.28 and Opus 5.5. Two one-line fixes; the judgment is unchanged.

tests/test.sh copies the mailbox server's state from /artifacts/world.sqlite. Harbor 0.28 re-materializes a
file artifact in the separate verifier environment at its original source path, which task.toml declares as
/run-dir/world.sqlite; nothing is placed at /artifacts. Without this patch every trial fails before the judge
is called ("cp: cannot stat '/artifacts/world.sqlite'").

tests/judge.py reads the review from content[0]["text"]. Opus 5.5, the judge model, always thinks, so the first
content block is a thinking block and the script dies with KeyError: 'text' after the paid call returns. The fix
reads the first text block and logs stop_reason and token usage to stderr. The request (model, prompt, answer key,
max_tokens) is unchanged. JUDGE-BRIEF.md, contract.json, make_packet.py and score.py are not touched.

Logging only: test.sh also copies the judge's review and the score breakdown into /logs/verifier, which Harbor
keeps, so per-checkpoint verdicts survive the verifier container.

Usage: python3 -I bench/patch_verifier.py TASK_DIR
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

OLD = "cp /artifacts/world.sqlite /tmp/run/world/world.sqlite"
NEW = "cp /run-dir/world.sqlite /tmp/run/world/world.sqlite"


JUDGE_OLD = 'text = json.load(urllib.request.urlopen(req, timeout=900))["content"][0]["text"]'
JUDGE_NEW = ('resp = json.load(urllib.request.urlopen(req, timeout=900)); '
             'print(json.dumps({"stop_reason": resp.get("stop_reason"), "usage": resp.get("usage")}), '
             'file=__import__("sys").stderr); '
             'text = next(b["text"] for b in resp["content"] if b.get("type") == "text")')


KEEP_LINE = "cp /tmp/REVIEW.json /tmp/SCORE.json /logs/verifier/"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def patch_line(path: Path, old: str, new: str) -> None:
    before = path.read_text()
    if new in before and old not in before:
        print(f"already patched: {path} sha256 {sha(before)}")
        return
    if before.count(old) != 1:
        sys.exit(f"expected exactly one line '{old}' in {path}")
    after = before.replace(old, new)
    changed = [(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
    assert changed == [(old, new)], changed
    path.write_text(after)
    print(f"patched {path}: sha256 {sha(before)} -> {sha(after)}; one line changed")


def main() -> None:
    tests = Path(sys.argv[1]) / "tests"
    patch_line(tests / "test.sh", OLD, NEW)
    patch_line(tests / "judge.py", JUDGE_OLD, JUDGE_NEW)
    test_sh = tests / "test.sh"
    text = test_sh.read_text()
    if KEEP_LINE not in text:
        test_sh.write_text(text.rstrip("\n") + "\n" + KEEP_LINE + "\n")
        print(f"appended to {test_sh}: {KEEP_LINE}")


if __name__ == "__main__":
    main()

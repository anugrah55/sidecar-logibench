"""Make the task's verifier find the run under Harbor 0.28. Changes one input path and nothing else.

tests/test.sh copies the mailbox server's state from /artifacts/world.sqlite. Harbor 0.28 re-materializes a
file artifact in the separate verifier environment at its original source path, which task.toml declares as
/run-dir/world.sqlite; nothing is placed at /artifacts. Without this patch every trial fails before the judge
is called ("cp: cannot stat '/artifacts/world.sqlite'"). judge.py, JUDGE-BRIEF.md, contract.json, make_packet.py
and score.py are not touched.

Usage: python3 -I bench/patch_verifier.py TASK_DIR
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

OLD = "cp /artifacts/world.sqlite /tmp/run/world/world.sqlite"
NEW = "cp /run-dir/world.sqlite /tmp/run/world/world.sqlite"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def main() -> None:
    test_sh = Path(sys.argv[1]) / "tests" / "test.sh"
    before = test_sh.read_text()
    if NEW in before and OLD not in before:
        print(f"already patched: {test_sh} sha256 {sha(before)}")
        return
    if before.count(OLD) != 1:
        sys.exit(f"expected exactly one line '{OLD}' in {test_sh}")
    after = before.replace(OLD, NEW)
    changed = [(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
    assert changed == [(OLD, NEW)], changed
    test_sh.write_text(after)
    print(f"patched {test_sh}: sha256 {sha(before)} -> {sha(after)}; one line changed")


if __name__ == "__main__":
    main()

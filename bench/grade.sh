#!/usr/bin/env bash
# Score a saved LogiBench job with the task's own, unmodified verifier (tests/test.sh -> tests/judge.py),
# using the Anthropic API key in .env.judge. One trial = one judge call. Refuses to start a regrade
# that would take the total past the budget (default 9 calls); every attempt is counted, even a failed one.
#
# Usage: bench/grade.sh JOB_DIR [GRADE_NAME]
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
job_dir="${1:?usage: bench/grade.sh JOB_DIR [GRADE_NAME]}"
name="${2:-$(basename "$job_dir")-grade-$(date +%H%M%S)}"
budget="${JUDGE_CALL_BUDGET:-9}"
ledger="$root/runs/raw/judge-calls.log"

[ -d "$job_dir" ] || { echo "no such job directory: $job_dir" >&2; exit 2; }
trials=$(find "$job_dir" -mindepth 2 -maxdepth 2 -name result.json | wc -l | tr -d ' ')
[ "$trials" -gt 0 ] || { echo "no trials under $job_dir" >&2; exit 2; }
used=0
[ -f "$ledger" ] && used=$(awk '{s += $2} END {print s + 0}' "$ledger")
if [ $((used + trials)) -gt "$budget" ]; then
  echo "judge budget: $used of $budget calls used; $trials more would go over" >&2
  exit 3
fi

set -a
# shellcheck disable=SC1091
. "$root/.env.judge"
set +a
case "${ANTHROPIC_API_KEY:-}" in
  sk-ant-oat*) echo ".env.judge holds a Claude subscription login token; the judge needs a Console API key" >&2; exit 4 ;;
  sk-ant-*) ;;
  *) echo ".env.judge has no Anthropic API key" >&2; exit 4 ;;
esac

mkdir -p "$(dirname "$ledger")"
printf '%s %s %s %s\n' "$(date -u +%FT%TZ)" "$trials" "$job_dir" "$name" >> "$ledger"
echo "judge calls: $used used, $trials now, budget $budget"
printf 'y\n' | uvx --python 3.12 harbor job regrade "$job_dir" -p "$root/task" -o "$root/jobs/grades" \
  --job-name "$name" -n 1

#!/usr/bin/env bash
# Score a saved LogiBench job with the task's verifier (tests/test.sh -> tests/judge.py; see bench/patch_verifier.py),
# using the Anthropic API key in .env.judge. One trial = one judge call. Refuses to start a regrade that would take
# the total past the budget; every attempt that may have reached the API is counted. Exits non-zero when a trial
# ends without a reward, so a chain of grades stops at the first failure.
#
# .env.judge: ANTHROPIC_API_KEY (required), JUDGE_MODEL (default claude-opus-5-5), JUDGE_CALL_BUDGET (default 9).
# Usage: bench/grade.sh JOB_DIR [GRADE_NAME]
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
job_dir="${1:?usage: bench/grade.sh JOB_DIR [GRADE_NAME]}"
name="${2:-$(basename "$job_dir")-grade-$(date +%H%M%S)}"
ledger="$root/runs/raw/judge-calls.log"

set -a
# shellcheck disable=SC1091
. "$root/.env.judge"
set +a
case "${ANTHROPIC_API_KEY:-}" in
  sk-ant-oat*) echo ".env.judge holds a Claude subscription login token; the judge needs a Console API key" >&2; exit 4 ;;
  sk-ant-*) ;;
  *) echo ".env.judge has no Anthropic API key" >&2; exit 4 ;;
esac
model="${JUDGE_MODEL:-claude-opus-5-5}"
budget="${JUDGE_CALL_BUDGET:-9}"

[ -d "$job_dir" ] || { echo "no such job directory: $job_dir" >&2; exit 2; }
trials=$(find "$job_dir" -mindepth 2 -maxdepth 2 -name result.json | wc -l | tr -d ' ')
[ "$trials" -gt 0 ] || { echo "no trials under $job_dir" >&2; exit 2; }
used=0
[ -f "$ledger" ] && used=$(awk '{s += $2} END {print s + 0}' "$ledger")
if [ $((used + trials)) -gt "$budget" ]; then
  echo "judge budget: $used of $budget calls used; $trials more would go over" >&2
  exit 3
fi

mkdir -p "$(dirname "$ledger")"
printf '%s %s %s %s %s\n' "$(date -u +%FT%TZ)" "$trials" "$job_dir" "$name" "$model" >> "$ledger"
echo "judge calls: $used used, $trials now, budget $budget, model $model"
uvx --python 3.12 harbor job regrade "$job_dir" -p "$root/task" -o "$root/jobs/grades" \
  --job-name "$name" -n 1 --ve "JUDGE_MODEL=$model"

found=$(find "$root/jobs/grades/$name" -path '*/verifier/reward.json' | wc -l | tr -d ' ')
if [ "$found" -lt "$trials" ]; then
  echo "grade $name: $found of $trials trials produced a reward; see $root/jobs/grades/$name/*/verifier/" >&2
  exit 5
fi
cat "$root/jobs/grades/$name"/*/verifier/reward.json
echo

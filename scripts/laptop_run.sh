#!/usr/bin/env bash
# One hourly crawl on a machine in Kazakhstan (the portal does not answer
# GitHub's US runners). Pulls the data branch, crawls for CRAWL_MINUTES,
# commits and pushes the results. Used by systemd/goszakup-crawl.service.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${CRAWL_DATA_DIR:-$REPO/../goszakup-crawl-data}"
MINUTES="${CRAWL_MINUTES:-50}"

git -C "$DATA" pull -q --rebase
cd "$REPO"
status=0
uv run --frozen scripts/crawl.py --out "$DATA/crawl" --minutes "$MINUTES" || status=$?

cd "$DATA"
git add crawl
if ! git diff --cached --quiet; then
  git commit -q -m "data: $(date -u +%FT%TZ) (laptop)"
  for i in 1 2 3 4 5; do
    git pull -q --rebase && git push -q && break
    sleep $((i * 10))
  done
fi
exit "$status"

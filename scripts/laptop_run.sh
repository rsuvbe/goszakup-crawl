#!/usr/bin/env bash
# One hourly crawl on a machine in Kazakhstan (the portal does not answer
# GitHub's US runners). Pulls the data branch, crawls for CRAWL_MINUTES,
# commits and pushes the results. Used by systemd/goszakup-crawl.service.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${CRAWL_DATA_DIR:-$REPO/../goszakup-crawl-data}"
MINUTES="${CRAWL_MINUTES:-50}"

# right after boot Wi-Fi may not be up yet: wait up to 3 min for the portal
for _ in $(seq 18); do
  curl -s -o /dev/null -m 10 https://old.goszakup.gov.kz/robots.txt && break
  sleep 10
done
# a failed pull must not cost the run: state.json is local, push retries below
git -C "$DATA" pull -q --rebase || echo "git pull failed, crawling with local state"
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

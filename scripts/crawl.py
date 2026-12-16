"""Collect new announcements by walking IDs (see goszakup_crawl/crawl.py).

Usage:
  uv run scripts/crawl.py --out crawl --minutes 50              # continue from crawl/state.json
  uv run scripts/crawl.py --out crawl --minutes 5 --start 18096980
  uv run scripts/crawl.py --out crawl --minutes 0 --start 18097000 --backfill 18063243 18096999
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from goszakup_crawl import categories, crawl  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("crawl"))
    ap.add_argument("--minutes", type=float, default=50)
    ap.add_argument("--start", type=int, help="first ID to check (overrides state.json)")
    ap.add_argument("--backfill", type=int, nargs=2, metavar=("FIRST", "LAST"),
                    help="older ID range to collect with time left after the newest IDs")
    ap.add_argument("--prefetch", default=",".join(sorted(categories.DEFAULT_PREFETCH)),
                    help="comma-separated primary categories whose lots and specs are fetched "
                         f"right away (default %(default)s; choices: {', '.join(categories.LABELS)})")
    args = ap.parse_args()
    prefetch = frozenset(filter(None, args.prefetch.split(",")))
    if unknown := prefetch - categories.LABELS.keys():
        ap.error(f"unknown categories: {', '.join(sorted(unknown))}")
    stats = crawl.run(args.out, args.minutes, args.start, log=lambda m: print(m, flush=True),
                      backfill=tuple(args.backfill) if args.backfill else None, prefetch=prefetch)
    print("summary:", ", ".join(f"{k}={v}" for k, v in stats.items()))


if __name__ == "__main__":
    main()

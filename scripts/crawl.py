"""Collect new announcements by walking IDs (see goszakup_crawl/crawl.py).

Usage:
  uv run scripts/crawl.py --out crawl --minutes 50              # continue from crawl/state.json
  uv run scripts/crawl.py --out crawl --minutes 5 --start 18096980
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from goszakup_crawl import crawl  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("crawl"))
    ap.add_argument("--minutes", type=float, default=50)
    ap.add_argument("--start", type=int, help="first ID to check (overrides state.json)")
    args = ap.parse_args()
    stats = crawl.run(args.out, args.minutes, args.start, log=lambda m: print(m, flush=True))
    print("summary:", ", ".join(f"{k}={v}" for k, v in stats.items()))


if __name__ == "__main__":
    main()

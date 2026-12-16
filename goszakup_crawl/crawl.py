"""Walk announcement IDs upward and record what is found.

Output (plain files, so a GitHub Actions run can commit them to the public
data branch; personal data in spec texts is masked, see redact.py):
  <out>/state.json                       next ID to check + IDs that answered 403
  <out>/announcements/YYYY-MM-DD.jsonl   one line per announcement seen that day

Every ID costs one request. Each announcement gets its categories from the
title (categories.py, no extra requests). Only announcements whose primary
category is in the prefetch set (default: IT) get the extra requests: the lots
tab and the tech-spec files, whose text is extracted and stored in the line;
the files themselves are not kept. Specs of other categories are fetched on
demand by the agent.

Order of work in a run: (1) re-check drafts, (2) new IDs up to the newest
announcement, (3) with the time left, the backfill range (an older gap kept
in state.json as {"next_id", "end_id"}), so fresh announcements come first.

403 means "exists but not public yet" (a draft). Drafts found at the head are
re-checked once, a day later; drafts in the backfill range are not re-checked
(about half of all IDs answer 403, re-checking all would double the load).
"""
import json
import tempfile
import time
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from . import announce, categories, extract, http, redact, specs

HEAD_MISSES = 30  # this many 404s in a row = we are past the newest announcement
FORBIDDEN_RECHECK_AFTER = timedelta(hours=24)
FORBIDDEN_PER_RUN = 40


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _json_default(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(type(value))


class State:
    def __init__(self, path: Path):
        self.path = path
        data = json.loads(path.read_text()) if path.exists() else {}
        self.next_id: int | None = data.get("next_id")
        self.forbidden: dict[str, dict] = data.get("forbidden", {})  # id -> {first_seen}
        self.backfill: dict | None = data.get("backfill")  # {"next_id", "end_id"} or None

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        data = {"next_id": self.next_id, "forbidden": self.forbidden, "backfill": self.backfill}
        tmp.write_text(json.dumps(data, indent=1, sort_keys=True))
        tmp.replace(self.path)

    def mark_forbidden(self, ann_id: int) -> None:
        self.forbidden.setdefault(str(ann_id), {"first_seen": _now().isoformat()})

    def recheck_candidates(self) -> list[int]:
        """Drafts seen at least a day ago, newest first; each is re-checked once."""
        now = _now()
        due = [int(k) for k, e in self.forbidden.items()
               if now - datetime.fromisoformat(e["first_seen"]) > FORBIDDEN_RECHECK_AFTER]
        return sorted(due, reverse=True)[:FORBIDDEN_PER_RUN]


def spec_texts(ann_id: int) -> list[dict]:
    """Download the announcement's tech specs to a temp dir and keep only their text."""
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for path in specs.download_specs(Path(tmp), ann_id):
            doc = extract.extract(path)
            out.append({"file": path.name, "fmt": doc.fmt, "language": doc.language, "pages": doc.pages,
                        "needs_ocr": doc.needs_ocr, "error": doc.error, "text": redact.redact(doc.text)})
    return out


def process(ann_id: int, prefetch: frozenset[str] = categories.DEFAULT_PREFETCH) -> dict:
    """Fetch one ID. Returns the JSON record (just the status if not public)."""
    ann = announce.fetch(ann_id)
    if ann.http_status != 200:
        return {"announce_id": ann_id, "http_status": ann.http_status}
    record = asdict(ann)
    record["categories"] = categories.classify(ann.title)
    record["is_it"] = record["categories"][0] == "it"
    if record["categories"][0] in prefetch:
        ann.lots = announce.parse_lots(http.get_text(announce.ANNOUNCE_URL.format(id=ann_id) + "?tab=lots"))
        record["lots"] = [asdict(lot) for lot in ann.lots]
        record["specs"] = spec_texts(ann_id)
    record["fetched_at"] = _now()
    return record


def run(out: Path, minutes: float, start: int | None = None, log=print,
        backfill: tuple[int, int] | None = None,
        prefetch: frozenset[str] = categories.DEFAULT_PREFETCH) -> dict:
    """Crawl for up to `minutes`. Returns counters for the run summary.

    start: jump the head cursor to this ID. backfill: (first, last) ID range to
    collect later with spare time. prefetch: primary categories that get
    lots and spec texts right away.
    """
    state = State(out / "state.json")
    if start is not None:
        state.next_id = start
    if backfill is not None:
        state.backfill = {"next_id": backfill[0], "end_id": backfill[1]}
    if state.next_id is None:
        raise SystemExit("no state yet: pass --start with the first announcement ID to check")

    deadline = time.monotonic() + minutes * 60
    stats = {"public": 0, "it": 0, "prefetched": 0, "forbidden": 0, "republished": 0, "errors": 0, "backfilled": 0}
    day_file = out / "announcements" / f"{_now():%Y-%m-%d}.jsonl"
    day_file.parent.mkdir(parents=True, exist_ok=True)

    def write(record: dict) -> None:
        with day_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=_json_default) + "\n")

    def handle(ann_id: int, remember_draft: bool = True) -> int | None:
        try:
            rec = process(ann_id, prefetch)
        except Exception as e:  # network trouble: keep the ID for the next run
            stats["errors"] += 1
            log(f"{ann_id}: error {e!r}")
            return None
        status = rec["http_status"]
        if status == 200:
            write(rec)
            stats["public"] += 1
            stats["it"] += rec["is_it"]
            stats["prefetched"] += "specs" in rec
            state.forbidden.pop(str(ann_id), None)
            log(f"{ann_id}: [{rec['categories'][0]}] {rec['title'][:70]}")
        elif status == 403:
            if remember_draft:
                state.mark_forbidden(ann_id)
            stats["forbidden"] += 1
        return status

    # 1. drafts seen a day ago that may be public now; one re-check each
    for ann_id in state.recheck_candidates():
        if time.monotonic() > deadline:
            break
        status = handle(ann_id, remember_draft=False)
        if status is None:
            break
        state.forbidden.pop(str(ann_id), None)
        stats["republished"] += status == 200
    state.save()

    # 2. new IDs
    misses, at_head, failed = 0, False, False
    while time.monotonic() < deadline:
        ann_id = state.next_id + misses
        status = handle(ann_id)
        if status is None:  # error: stop here, retry this ID next run
            failed = True
            break
        if status == 404:
            misses += 1
            if misses >= HEAD_MISSES:
                log(f"reached the newest announcement (next to check: {state.next_id})")
                at_head = True
                break
            continue
        state.next_id = ann_id + 1  # 404s before a found ID were gaps, skip them
        misses = 0
        state.save()
    state.save()

    # 3. older gap, only with the time left after the head is caught up
    while at_head and not failed and state.backfill and time.monotonic() < deadline:
        ann_id = state.backfill["next_id"]
        if ann_id > state.backfill["end_id"]:
            log("backfill finished")
            state.backfill = None
            break
        if handle(ann_id, remember_draft=False) is None:
            break
        state.backfill["next_id"] = ann_id + 1
        stats["backfilled"] += 1
        state.save()
    state.save()

    stats["next_id"] = state.next_id
    stats["backfill_next"] = state.backfill["next_id"] if state.backfill else None
    return stats

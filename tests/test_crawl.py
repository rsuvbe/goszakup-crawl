import json

from goszakup_crawl import announce, crawl, http
from goszakup_crawl.announce import Announcement

PAGES = {
    100: Announcement(100, 200, number="100-1", title="Продукты питания"),
    102: Announcement(102, 200, number="102-1", title="Ноутбуки для школы"),
    103: Announcement(103, 403),
}


def fake_fetch(ann_id, with_lots=False):
    return PAGES.get(ann_id, Announcement(ann_id, 404))


def setup(monkeypatch):
    calls = []
    monkeypatch.setattr(announce, "fetch", lambda i, with_lots=False: calls.append(i) or fake_fetch(i))
    monkeypatch.setattr(http, "get_text", lambda url: "<table></table>")
    monkeypatch.setattr(crawl, "spec_texts", lambda i: [{"file": "ts.pdf", "text": "..."}])
    return calls


def read_records(out):
    return [json.loads(line) for f in (out / "announcements").glob("*.jsonl") for line in f.open()]


def test_walks_ids_skips_gaps_and_stops_at_head(tmp_path, monkeypatch):
    calls = setup(monkeypatch)
    stats = crawl.run(tmp_path, minutes=1, start=100, log=lambda m: None)

    recs = read_records(tmp_path)
    assert [r["announce_id"] for r in recs] == [100, 102]
    assert recs[0]["is_it"] is False and "specs" not in recs[0]   # not IT: one request only
    assert recs[1]["is_it"] is True and recs[1]["specs"][0]["file"] == "ts.pdf"
    assert stats["public"] == 2 and stats["it"] == 1 and stats["forbidden"] == 1
    # 101 was a gap, 103 a draft; head reached after HEAD_MISSES 404s
    assert stats["next_id"] == 104
    assert calls[-1] == 104 + crawl.HEAD_MISSES - 1

    state = json.loads((tmp_path / "state.json").read_text())
    assert state["next_id"] == 104 and list(state["forbidden"]) == ["103"]


def test_next_run_continues_and_rechecks_drafts(tmp_path, monkeypatch):
    setup(monkeypatch)
    crawl.run(tmp_path, minutes=1, start=100, log=lambda m: None)

    # the draft got published; make it old enough to be re-checked
    PAGES[103] = Announcement(103, 200, number="103-1", title="Картриджи")
    state = json.loads((tmp_path / "state.json").read_text())
    state["forbidden"]["103"]["last_checked"] = "2000-01-01T00:00:00+00:00"
    state["forbidden"]["103"]["first_seen"] = crawl._now().isoformat()
    (tmp_path / "state.json").write_text(json.dumps(state))
    try:
        stats = crawl.run(tmp_path, minutes=1, log=lambda m: None)
    finally:
        PAGES[103] = Announcement(103, 403)

    assert stats["republished"] == 1
    assert json.loads((tmp_path / "state.json").read_text())["forbidden"] == {}
    assert read_records(tmp_path)[-1]["announce_id"] == 103


def test_network_error_keeps_id_for_next_run(tmp_path, monkeypatch):
    setup(monkeypatch)

    def broken(i, with_lots=False):
        raise TimeoutError

    monkeypatch.setattr(announce, "fetch", broken)
    stats = crawl.run(tmp_path, minutes=1, start=500, log=lambda m: None)
    assert stats["errors"] == 1 and stats["next_id"] == 500

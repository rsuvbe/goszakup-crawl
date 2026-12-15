import multiprocessing
import time

from goszakup_crawl import http


def _hit(lock_path, out):
    http.LOCK_FILE = lock_path
    with http._slot(0.5):
        out.put(time.time())


def test_pause_is_shared_between_processes(tmp_path):
    lock = tmp_path / "rate"
    out = multiprocessing.Queue()
    procs = [multiprocessing.Process(target=_hit, args=(lock, out)) for _ in range(3)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    times = sorted(out.get() for _ in procs)
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert all(g >= 0.45 for g in gaps), gaps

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


def _hang(lock_path, started):
    http.LOCK_FILE = lock_path
    with http._slot(0.3):
        started.set()
        time.sleep(3)  # the portal does not answer


def test_hung_request_does_not_block_others(tmp_path, monkeypatch):
    lock, started = tmp_path / "rate", multiprocessing.Event()
    p = multiprocessing.Process(target=_hang, args=(lock, started))
    p.start()
    assert started.wait(10)
    monkeypatch.setattr(http, "LOCK_FILE", lock)
    t0 = time.time()
    with http._slot(0.3):
        waited = time.time() - t0
    p.terminate()
    p.join()
    assert waited < 1.5

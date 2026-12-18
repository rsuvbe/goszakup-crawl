"""Polite HTTP client for goszakup: one shared pause between requests, retries.

The portal's robots.txt asks for Crawl-delay: 5, so every request waits until
5 s have passed since the previous one started. The portal sometimes hangs for a
minute; timeouts and 5xx are retried with a growing pause. 4xx are not
retried: they are answers (403 = not public, 404 = no such page).

The pause is shared between processes on one machine (a lock file holds the
time of the last request), so the crawler and an archive download running at
the same time still make one request per 5 s together.
"""
import fcntl
import os
import struct
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

PORTAL = "https://old.goszakup.gov.kz"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) research-bot"
CRAWL_DELAY = 5.0
TIMEOUT = 60
RETRIES = 3

HTTPError = urllib.error.HTTPError

LOCK_FILE = Path(os.environ.get("GOSZAKUP_RATE_FILE", Path.home() / ".cache" / "goszakup-crawl.rate"))


@contextmanager
def _slot(delay: float):
    """Wait until `delay` s after the last request on this machine started, record the time, run.

    The lock covers only the pause, not the request: the portal sometimes hangs for a minute, and one
    hung request of the hourly crawl must not block a user waiting in the browser extension."""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "a+b") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        raw = f.read(8)
        last = struct.unpack("d", raw)[0] if len(raw) == 8 else 0.0
        pause = delay - (time.time() - last)
        if pause > 0:
            time.sleep(pause)
        f.seek(0)
        f.truncate()
        f.write(struct.pack("d", time.time()))
        f.flush()
        fcntl.flock(f, fcntl.LOCK_UN)
    yield


def get(url: str, delay: float = CRAWL_DELAY) -> tuple[bytes, dict[str, str]]:
    """GET url after waiting out the crawl delay. Returns (body, headers)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(RETRIES + 1):
        time.sleep(2 * delay * attempt)  # extra 10, 20, 30 s before retries, outside the shared lock
        try:
            with _slot(delay):
                with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                    return resp.read(), dict(resp.headers)
        except HTTPError as e:
            if e.code < 500 or attempt == RETRIES:
                raise
        except (TimeoutError, urllib.error.URLError, ConnectionError):
            if attempt == RETRIES:
                raise
    raise AssertionError("unreachable")


def get_text(url: str, delay: float = CRAWL_DELAY) -> str:
    return get(url, delay)[0].decode("utf-8", "replace")

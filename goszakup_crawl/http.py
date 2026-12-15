"""Polite HTTP client for goszakup: one shared pause between requests, retries.

The portal's robots.txt asks for Crawl-delay: 5, so every request waits until
5 s have passed since the previous one. The portal sometimes hangs for a
minute; timeouts and 5xx are retried with a growing pause. 4xx are not
retried: they are answers (403 = not public, 404 = no such page).
"""
import time
import urllib.error
import urllib.request

PORTAL = "https://old.goszakup.gov.kz"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) research-bot"
CRAWL_DELAY = 5.0
TIMEOUT = 60
RETRIES = 3

HTTPError = urllib.error.HTTPError

_last_request = 0.0


def _wait(delay: float) -> None:
    pause = delay - (time.monotonic() - _last_request)
    if pause > 0:
        time.sleep(pause)


def get(url: str, delay: float = CRAWL_DELAY) -> tuple[bytes, dict[str, str]]:
    """GET url after waiting out the crawl delay. Returns (body, headers)."""
    global _last_request
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(RETRIES + 1):
        _wait(delay * (1 + 2 * attempt))  # 5 s, then 15, 25, 35 s before retries
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.read(), dict(resp.headers)
        except HTTPError as e:
            if e.code < 500 or attempt == RETRIES:
                raise
        except (TimeoutError, urllib.error.URLError, ConnectionError):
            if attempt == RETRIES:
                raise
        finally:
            _last_request = time.monotonic()
    raise AssertionError("unreachable")


def get_text(url: str, delay: float = CRAWL_DELAY) -> str:
    return get(url, delay)[0].decode("utf-8", "replace")

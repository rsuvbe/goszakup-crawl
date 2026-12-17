"""Download the tech-spec files (ТС / ТЗ) of goszakup announcements, no login.

How the portal serves them (checked 2026-12-15):
  1. old.goszakup.gov.kz/ru/announce/index/<ID>?tab=documents
       rows "<doc name> ... actionModalShowFiles(<ID>,<GROUP>)"; GROUP differs by
       procurement type (101/102/103 for price offers, 710 for tenders), so match by name.
  2. old.goszakup.gov.kz/ru/announce/actionAjaxModalShowFiles/<ID>/<GROUP>
       HTML table with links https://v3bl.goszakup.gov.kz/files/download_file/<a>/<b>/
  3. that link returns the file itself (xlsx / docx / pdf), Content-Disposition has the name.
robots.txt asks Crawl-delay 5, so every request waits 5 s.

CLI: scripts/fetch_ts.py
"""
import html
import re
import urllib.parse
from pathlib import Path

from .http import PORTAL, get

BASE = PORTAL + "/ru/announce"
SPEC_RE = re.compile(r"техническ|техникалық", re.I)


def doc_groups(ann_id: int) -> list[tuple[int, str]]:
    page = get(f"{BASE}/index/{ann_id}?tab=documents")[0].decode("utf-8", "replace")
    rows = re.findall(r"<tr>\s*<td>\s*([^<]+?)\s*</td>.*?actionModalShowFiles\(\d+,(\d+)\)", page, re.S)
    return [(int(g), html.unescape(name)) for name, g in rows]


def file_links(ann_id: int, group: int) -> list[str]:
    page = get(f"{BASE}/actionAjaxModalShowFiles/{ann_id}/{group}")[0].decode("utf-8", "replace")
    return sorted(set(re.findall(r"https://v3bl\.goszakup\.gov\.kz/files/download_file/\d+/\d+/", page)))


def filename(headers: dict, fallback: str) -> str:
    cd = headers.get("Content-Disposition", "")
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd)
    name = urllib.parse.unquote(m.group(1)) if m else fallback
    try:  # http.client decodes header bytes as latin-1; the portal sends UTF-8
        name = name.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    if re.search(r"(_[0-9A-F]{2}){4}", name):  # some names come percent-encoded with "_" for "%"
        stem, dot, ext = name.rpartition(".")
        stem = urllib.parse.unquote(re.sub(r"_([0-9A-F]{2})", r"%\1", stem), errors="replace")
        name = f"{stem}{dot}{ext}" if dot else stem
    return re.sub(r"[/\\\x00]", "_", name)[:150]


# Digital-signature key containers and certificates sometimes get attached to the
# documentation by mistake (seen: GOST512_*.p12). They are someone's keys, never a
# spec: not saved.
KEY_FILE_RE = re.compile(r"\.(p12|pfx|key|pem|cer|crt|jks|p7b)$", re.I)


def is_key_file(name: str) -> bool:
    return bool(KEY_FILE_RE.search(name.strip()))


def download_specs(out: Path, ann_id: int) -> list[Path]:
    """Save every tech-spec file of one announcement under out/<ann_id>/ (key files skipped)."""
    saved = []
    for group, _name in doc_groups(ann_id):
        if not SPEC_RE.search(_name):
            continue
        for link in file_links(ann_id, group):
            body, headers = get(link)
            name = filename(headers, link.rstrip("/").split("/")[-1])
            if is_key_file(name):
                continue
            dest = out / str(ann_id) / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(body)
            saved.append(dest)
    return saved

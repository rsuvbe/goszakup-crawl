"""Results of an announcement: winners, contracts and protocols.

Three tabs of old.goszakup.gov.kz/ru/announce/index/<ID>, public, no login:
  ?tab=winners    per lot: status, winner (BIN + name), second place
  ?tab=contracts  per lot: contract number, status, contract sum (without VAT), supplier
  ?tab=protocols  protocol list (type, number, date, status) with links to PDFs on
                  v3bl.goszakup.gov.kz; the "итогов" protocol lists every bid

Personal data: protocol PDFs name the officials of the customer; we keep only
the parsed bids (company, BIN, price, time, admitted or not), never the text.
"""
import re
from dataclasses import dataclass, field
from decimal import Decimal

from . import http
from .announce import ANNOUNCE_URL, _number, _text

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_BIN = re.compile(r"^(\d{12})\s+(.*)$")


@dataclass
class LotResult:
    lot_id: int | None          # portal lot id (= lots.lot_id of the archive registry)
    lot_number: str
    name: str
    amount: Decimal | None      # planned
    status: str
    winner_bin: str | None = None
    winner_name: str | None = None
    second_bin: str | None = None
    second_name: str | None = None


@dataclass
class Contract:
    lot_id: int | None
    lot_number: str
    number: str
    kind: str                   # "Основной договор", ...
    status: str
    planned: Decimal | None
    amount: Decimal | None      # contract sum without VAT
    paid: Decimal | None        # executed sum without VAT
    supplier_name: str
    supplier_bin: str
    supplier_role: str          # "Победитель", ...


@dataclass
class Protocol:
    kind: str                   # panel heading, e.g. "Протокол итогов"
    number: str
    published_at: str
    status: str
    url: str | None


@dataclass
class Results:
    announce_id: int
    lots: list[LotResult] = field(default_factory=list)
    contracts: list[Contract] = field(default_factory=list)
    protocols: list[Protocol] = field(default_factory=list)


def _tab_body(page: str) -> str:
    page = _COMMENT.sub("", page)
    start = page.find("tab-content")
    end = page.find("Main content end", start)
    return page[start:end if end > 0 else None]


def _party(cell_html: str) -> tuple[str | None, str | None]:
    text = _text(cell_html)
    if not text:
        return None, None
    m = _BIN.match(text)
    return (m.group(1), m.group(2)) if m else (None, text)


def parse_winners(page: str) -> list[LotResult]:
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", _tab_body(page), re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(cells) != 6:
            continue
        lot_id = re.search(r'data-id="(\d+)"', cells[0])
        win_bin, win_name = _party(cells[4])
        sec_bin, sec_name = _party(cells[5])
        out.append(LotResult(int(lot_id.group(1)) if lot_id else None, _text(cells[0]), _text(cells[1]),
                             _number(_text(cells[2])), _text(cells[3]), win_bin, win_name, sec_bin, sec_name))
    return out


def parse_contracts(page: str) -> list[Contract]:
    out = []
    for table in re.findall(r"<table[^>]*>(.*?)</table>", _tab_body(page), re.S):
        head = re.search(r'data-id="(\d+)"[^>]*>(.*?)</a>', table, re.S)
        lot_number = ""
        if head:
            m = re.match(r"Лот №\s*(\S+?):", _text(head.group(2)))
            lot_number = m.group(1) if m else ""
        for row in re.findall(r"<tr>(.*?)</tr>", table, re.S):
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            if len(cells) != 8:
                continue
            number = re.search(r">\s*([^<]+?)\s*<br", cells[0])
            kind = re.search(r"<small>(.*?)</small>", cells[0], re.S)
            out.append(Contract(
                int(head.group(1)) if head else None, lot_number,
                number.group(1).strip() if number else _text(cells[0]), _text(kind.group(1)) if kind else "",
                _text(cells[1]), _number(_text(cells[2])), _number(_text(cells[3])), _number(_text(cells[4])),
                _text(cells[5]), _text(cells[6]), _text(cells[7])))
    return out


def parse_protocols(page: str) -> list[Protocol]:
    """Panels differ by purchase method ("Протокол итогов": № | date | link | details |
    status; open tenders also have e.g. "Протокол обсуждения документации": document |
    author | organisation | created | signature), so columns are found by header.
    Authors are officials: not kept."""
    out = []
    body = _tab_body(page)
    for panel in re.split(r'<div class="panel-heading">', body)[1:]:
        kind = _text(panel.split("</div>", 1)[0])
        header: list[str] = []
        for row in re.findall(r"<tr>(.*?)</tr>", panel, re.S):
            if "<th" in row:
                header = [_text(h).lower() for h in re.findall(r"<th[^>]*>(.*?)</th>", row, re.S)]
                continue
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            if len(cells) < 3 or len(cells) != len(header):
                continue

            def col(*keys: str) -> str:
                for i, h in enumerate(header):
                    if any(k in h for k in keys):
                        return _text(cells[i])
                return ""

            url = re.search(r'href="(https://v3bl\.goszakup\.gov\.kz/files/download_file/[^"]+)"', row)
            number = col("№ протокола") or col("документ")
            if not number:
                continue
            date = col("дата")
            if not re.match(r"\d{4}-\d\d-\d\d", date):
                date = ""
            out.append(Protocol(kind, number, date, col("статус"), url.group(1) if url else None))
    return out


def fetch(announce_id: int) -> Results:
    """Three requests (winners, contracts, protocols); PDFs are not downloaded here."""
    url = ANNOUNCE_URL.format(id=announce_id)
    return Results(announce_id,
                   lots=parse_winners(http.get_text(url + "?tab=winners")),
                   contracts=parse_contracts(http.get_text(url + "?tab=contracts")),
                   protocols=parse_protocols(http.get_text(url + "?tab=protocols")))

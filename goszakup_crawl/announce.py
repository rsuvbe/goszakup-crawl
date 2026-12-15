"""Announcement pages: old.goszakup.gov.kz/ru/announce/index/<ID>.

The registry list on the old portal froze on 2026-12-06, but announcement
pages are still served by number, including ones published on the new
platform zakup.gov.kz (numbering continues). So new announcements are found
by walking IDs upward.

Status codes seen: 200 = announcement, 403 = exists but not public
(probably a draft, may become public later), 404 = no such ID yet.

Personal data on the page (representative's full name, e-mail) is not parsed.
"""
import html
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from . import http

ANNOUNCE_URL = http.PORTAL + "/ru/announce/index/{id}"

_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", fragment))).strip()


def _number(text: str) -> Decimal | None:
    cleaned = text.replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(cleaned) if cleaned else None
    except InvalidOperation:
        return None


def _date(text: str) -> datetime | None:
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


@dataclass
class AnnounceLot:
    lot_number: str
    customer: str
    name: str
    description: str
    price: Decimal | None
    quantity: Decimal | None
    unit: str
    amount: Decimal | None
    status: str


@dataclass
class Announcement:
    announce_id: int
    http_status: int
    number: str = ""
    title: str = ""
    status: str = ""
    published_at: datetime | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    method: str = ""
    purchase_type: str = ""
    subject_type: str = ""
    organizer: str = ""  # BIN + organization name
    lots_count: int | None = None
    amount: Decimal | None = None
    lots: list[AnnounceLot] = field(default_factory=list)


def parse_general(announce_id: int, page: str) -> Announcement:
    """Header fields (label + input) and the "Общие сведения" table (th + td)."""
    fields = {_text(label): html.unescape(value).strip()
              for label, value in re.findall(r"<label[^>]*>(.*?)</label>.*?value=\"([^\"]*)\"", page, re.S)}
    info = {_text(th): _text(td) for th, td in re.findall(r"<th>(.*?)</th>\s*<td>(.*?)</td>", page, re.S)}
    lots_count = info.get("Кол-во лотов в объявлении", "")
    return Announcement(
        announce_id=announce_id,
        http_status=200,
        number=fields.get("Номер объявления", ""),
        title=fields.get("Наименование объявления", ""),
        status=fields.get("Статус объявления", ""),
        published_at=_date(fields.get("Дата публикации объявления", "")),
        start_at=_date(fields.get("Срок начала приема заявок", "")),
        end_at=_date(fields.get("Срок окончания приема заявок", "")),
        method=info.get("Способ проведения закупки", ""),
        purchase_type=info.get("Тип закупки", ""),
        subject_type=info.get("Вид предмета закупок", ""),
        organizer=info.get("Организатор", ""),
        lots_count=int(lots_count) if lots_count.isdigit() else None,
        amount=_number(info.get("Сумма закупки", "")),
    )


def parse_lots(page: str) -> list[AnnounceLot]:
    """Rows of the "Лоты" tab: № | lot number | customer | name | description |
    price | qty | unit | planned sum | year 1..3 sums | status | checkbox."""
    lots = []
    for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
        if "btn-select-lot" not in row:
            continue
        cells = [_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) < 13:
            continue
        lots.append(AnnounceLot(
            lot_number=cells[1], customer=cells[2], name=cells[3], description=cells[4],
            price=_number(cells[5]), quantity=_number(cells[6]), unit=cells[7],
            amount=_number(cells[8]), status=cells[12],
        ))
    return lots


def fetch(announce_id: int, with_lots: bool = False) -> Announcement:
    """Fetch one announcement; 403/404 come back as Announcement(http_status=...)."""
    try:
        page = http.get_text(ANNOUNCE_URL.format(id=announce_id))
    except http.HTTPError as e:
        if e.code in (403, 404):
            return Announcement(announce_id, e.code)
        raise
    ann = parse_general(announce_id, page)
    if with_lots:
        ann.lots = parse_lots(http.get_text(ANNOUNCE_URL.format(id=announce_id) + "?tab=lots"))
    return ann

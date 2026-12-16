"""Bids from a results protocol PDF ("Протокол об итогах").

Two layouts are parsed:
  - price-offer request (ЗЦП): per lot, a table "Потенциальными поставщиками
    представлены следующие ценовые предложения: N" with one row per bid:
      № | supplier | BIN/IIN | unit price | sum per art. 13 | total | submitted at
    plus a table of bids rejected automatically by the portal (with reason);
  - one source after a failed purchase (ИОИ): one invited supplier and its price.
Open tenders (ОК) have a different, longer protocol: kind = "other", no bids.

Personal data: officials' names in the protocol are never kept. A sole
proprietor (ИП) is identified by an IIN, a personal number; is_person() tells
them apart from companies so callers can mask IINs before publishing.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pdfplumber

_ID = r"(\d{12})"
_NUM = r"(\d+(?:\.\d+)?)"
_DT = r"(\d\d\.\d\d\.\d{4} \d\d:\d\d:\d\d)"
_BID_ROW = re.compile(rf"^(\d+) (.+?) {_ID} {_NUM} {_NUM} {_NUM} {_DT}(?:\.\d+)?$")
_REJECTED_ROW = re.compile(rf"^(\d+) (.+?) {_ID} (.+)$")
_LOT = re.compile(r"^Лот № (\S+)$")
_ONE_SOURCE_PRICE = re.compile(rf"^{_NUM} {_NUM} {_DT}")


@dataclass
class Bid:
    lot_number: str
    rank: int                       # order in the protocol (by price for ЗЦП)
    supplier_name: str
    supplier_id: str                # BIN (company) or IIN (person)
    unit_price: Decimal | None
    total: Decimal | None
    art13: Decimal | None = None    # "сумма в соответствии со статьей 13 Закона"
    submitted_at: datetime | None = None
    rejected: bool = False
    reject_reason: str = ""


@dataclass
class LotOutcome:
    lot_number: str
    planned_unit_price: Decimal | None = None
    planned_total: Decimal | None = None
    quantity: Decimal | None = None
    bids_declared: int | None = None      # "...ценовые предложения: N"
    winner_id: str | None = None
    second_id: str | None = None
    failed_reason: str = ""               # "no_bids" | "one_bid" | "other" when the purchase failed


@dataclass
class ParsedProtocol:
    kind: str                             # "zcp" | "one_source" | "other"
    lots: list[LotOutcome] = field(default_factory=list)
    bids: list[Bid] = field(default_factory=list)


def is_person(iin_or_bin: str) -> bool:
    """IIN (person) vs BIN (company): the 5th digit is 0-3 for people
    (month of birth's first digit), 4-6 for legal entities."""
    return len(iin_or_bin) == 12 and iin_or_bin[4] in "0123"


def pdf_text(path: Path) -> str:
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def _dec(s: str | None) -> Decimal | None:
    return Decimal(s) if s else None


def _dt(s: str) -> datetime:
    return datetime.strptime(s, "%d.%m.%Y %H:%M:%S")


def _russian_part(text: str) -> str:
    """Protocols often come in Kazakh then Russian; keep the Russian copy."""
    i = text.find("Протокол об итогах")
    return text[i:] if i >= 0 else text


def parse(text: str) -> ParsedProtocol:
    text = _russian_part(text)
    head = text[:400]
    if "из одного источника" in head.lower() or re.search(r"-ИОИ\d", head):
        return _parse_one_source(text)
    if "ценовые предложения" in text:
        return _parse_zcp(text)
    return ParsedProtocol("other")


def _failed_reason(text: str) -> str:
    if "отсутствием представленных" in text:
        return "no_bids"
    if "одного ценового" in text:
        return "one_bid"
    return "other"


def _parse_zcp(text: str) -> ParsedProtocol:
    out = ParsedProtocol("zcp")
    lot: LotOutcome | None = None
    section = None          # "bids" | "rejected" | None
    last: Bid | None = None
    lines = [x.strip() for x in text.splitlines()]
    for i, line in enumerate(lines):
        prev = lines[i - 1] if i else ""
        if m := _LOT.match(line):
            lot = LotOutcome(m.group(1))
            out.lots.append(lot)
            section, last = None, None
            continue
        if lot is None:
            continue
        if line.startswith("Запланированная цена за единицу"):
            lot.planned_unit_price = _dec(line.rsplit(" ", 1)[-1])
        elif line.startswith("Запланированная сумма"):
            lot.planned_total = _dec(line.rsplit(" ", 1)[-1])
        elif line.startswith("Количество"):
            lot.quantity = _dec(line.rsplit(" ", 1)[-1].replace(",", "."))
        elif "автоматически отклоненные" in line:
            section, last = "rejected", None
        elif "представлены следующие ценовые предложения" in line:
            section, last = "bids", None
            lot.bids_declared = int(line.rsplit(":", 1)[-1].strip() or 0)
        elif line.startswith("1. Определить победителем") or line.startswith("Признать"):
            section, last = None, None
            if m := re.search(rf"победителем по лоту № \S+ : {_ID}", line):
                lot.winner_id = m.group(1)
            if m := re.search(rf"второе место {_ID}", line):
                lot.second_id = m.group(1)
            if "несостоявшейся" in line:
                # the reason may wrap onto the next line; a footnote listing both reasons follows
                lot.failed_reason = _failed_reason(line) if _failed_reason(line) != "other" else "pending"
        elif lot.failed_reason == "pending":
            lot.failed_reason = _failed_reason(prev + " " + line.split("Примечание")[0])
        elif lot.winner_id and not lot.second_id and re.match(_ID, line):
            lot.second_id = line[:12]       # "занявшим второе место" wraps to this line
        elif section == "bids" and (m := _BID_ROW.match(line)):
            last = Bid(lot.lot_number, int(m.group(1)), m.group(2), m.group(3), _dec(m.group(4)), _dec(m.group(6)),
                       art13=_dec(m.group(5)), submitted_at=_dt(m.group(7)))
            out.bids.append(last)
        elif section == "rejected" and (m := _REJECTED_ROW.match(line)):
            last = Bid(lot.lot_number, int(m.group(1)), m.group(2), m.group(3), None, None,
                       rejected=True, reject_reason=m.group(4))
            out.bids.append(last)
        elif section and last and line and not line[0].isdigit() and not line.startswith(("№", "/ УНП", "БИН")):
            last.supplier_name += " " + line    # a long name wraps onto the next line
    return out


def _parse_one_source(text: str) -> ParsedProtocol:
    out = ParsedProtocol("one_source")
    lot_m = re.search(r"№ лота: (\S+)", text)
    lot = LotOutcome(lot_m.group(1) if lot_m else "")
    out.lots.append(lot)
    sup = re.search(rf"Информация о приглашенном потенциальном поставщике:.*?\n.*?\n(.+?) {_ID}", text, re.S)
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("Информация о ценовом предложении") and i + 2 < len(lines):
            if m := _ONE_SOURCE_PRICE.match(lines[i + 2].strip()):
                lot.planned_total = _dec(m.group(1))
                if sup:
                    out.bids.append(Bid(lot.lot_number, 1, sup.group(1).strip(), sup.group(2),
                                        None, _dec(m.group(2)), submitted_at=_dt(m.group(3))))
                    lot.bids_declared = 1
                    lot.winner_id = sup.group(2) if "Решено заключить договор" in text else None
    return out

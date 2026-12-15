from datetime import datetime
from decimal import Decimal
from pathlib import Path

from goszakup_crawl.announce import parse_general, parse_lots
from goszakup_crawl.categories import is_it

FIX = Path(__file__).parent / "fixtures"


def test_parse_general():
    a = parse_general(18096991, (FIX / "announce_general.html").read_text(encoding="utf-8"))
    assert a.number == "18096991-1"
    assert a.title == "Ноутбук согласно технической спецификации"
    assert a.status.startswith("Опубликовано")
    assert a.published_at == datetime(2026, 12, 15, 19, 9, 33)
    assert a.end_at == datetime(2026, 12, 18, 19, 15)
    assert a.method == "Запрос ценовых предложений"
    assert a.subject_type == "Товар"
    assert a.organizer.startswith("120340014579 ")
    assert a.lots_count == 1
    assert a.amount == Decimal("450000.00")


def test_parse_general_skips_personal_data():
    a = parse_general(1, (FIX / "announce_general.html").read_text(encoding="utf-8"))
    values = " ".join(str(v) for v in vars(a).values())
    assert "ИВАНОВ" not in values and "@" not in values


def test_parse_lots():
    [lot] = parse_lots((FIX / "announce_lots.html").read_text(encoding="utf-8"))
    assert lot.lot_number == "89377271-ЗЦП1"
    assert lot.name == "Ноутбук"
    assert lot.price == Decimal("450000.00") and lot.quantity == Decimal("1")
    assert lot.unit == "Комплект"
    assert lot.status.startswith("Опубликован")


def test_is_it():
    assert is_it("Ноутбук согласно технической спецификации")
    assert is_it("Приобретение МФУ и картриджей")
    assert is_it("Компьютерлік техника сатып алу")
    assert not is_it("Услуги по вывозу ТБО")
    assert not is_it("Продукты питания")

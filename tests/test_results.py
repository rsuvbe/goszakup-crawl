from datetime import datetime
from decimal import Decimal
from pathlib import Path

from goszakup_crawl import protocols, results

FIX = Path(__file__).parent / "fixtures"

# synthetic protocol texts: real layout, made-up companies and IDs
ZCP = """Протокол об итогах 1000001-ЗЦП1
Лот № 900001-ЗЦП2
Наименование лота Картридж
Запланированная цена за единицу, тенге 8000
Запланированная сумма, тенге 160000
Количество 20
Ценовые предложения потенциальных поставщиков, автоматически отклоненные веб-порталом: 1
№ Наименование поставщика БИН (ИИН) / ИНН / УНП Причина отклонения
1 ТОО "Опоздавший" 120540000001 Не соответствует требованиям
Потенциальными поставщиками представлены следующие ценовые предложения: 2
БИН (ИИН) / ИНН Цена за Сумма в соответствии со статьей Общая сумма Дата и время подачи заявки (по
№ Наименование поставщика
/ УНП единицу 13 Закона поставщика хронологии)
1 ИП Тестов 900101300001 3700 3500 74000 07.12.2026 10:10:09
2 Товарищество с ограниченной ответственностью "Очень Длинное 230540000002 3999 3201 79980 07.12.2026 15:58:48
Название"
1. Определить победителем по лоту № 900001-ЗЦП2 : 900101300001 ИП Тестов , потенциальным поставщиком, занявшим второе место
230540000002 Товарищество с ограниченной ответственностью "Очень Длинное Название"
Лот № 900002-ЗЦП1
Запланированная сумма, тенге 150000
Потенциальными поставщиками представлены следующие ценовые предложения: 0
Признать государственную закупку Принтер по лоту № 900002-ЗЦП1 несостоявшейся в связи с отсутствием представленных ценовых
предложений
Лот № 900004-ЗЦП1
Потенциальными поставщиками представлены следующие ценовые предложения: 1
1 ТОО "Один" 230540000005 5220 0 20880 07.12.2026 15:58:48
Признать государственную закупку по лоту № 900004-ЗЦП1 несостоявшейся в связи с представлением одного ценового предложения
Примечание: *Одно из следующих значений: «отсутствием представленных ценовых предложений», «представлением одного ценового предложения».
"""

ONE_SOURCE = """Хаттама (казахская часть пропускается)
Протокол об итогах государственных закупок способом из одного источника по несостоявшимся закупкам №1000002-ИОИ1
№ лота: 900003-ОИ2
Информация о приглашенном потенциальном поставщике:
Наименование поставщика БИН (ИИН) / ИНН / УНП Реквизиты
ТОО "Сервис" 050540000003 Адрес: КАЗАХСТАН
Информация о ценовом предложении потенциального поставщика:
Выделенная сумма Цена поставщика Дата и время предоставления ценового предложения
195000 190000 04.12.2026 16:44:02.762
Решено заключить договор о закупках способом «Из одного источника по несостоявшимся закупкам»
"""


def test_zcp_bids_winner_and_failed_lot():
    p = protocols.parse(ZCP)
    assert p.kind == "zcp"
    won, failed, single = p.lots
    assert single.failed_reason == "one_bid"
    assert (won.winner_id, won.second_id, won.bids_declared) == ("900101300001", "230540000002", 2)
    assert won.planned_unit_price == Decimal("8000") and won.quantity == Decimal("20")
    assert (failed.failed_reason, failed.winner_id) == ("no_bids", None)
    rejected, first, second, _ = p.bids
    assert rejected.rejected and rejected.reject_reason == "Не соответствует требованиям"
    assert first.unit_price == Decimal("3700") and first.total == Decimal("74000")
    assert first.submitted_at == datetime(2026, 12, 7, 10, 10, 9)
    assert second.supplier_name.endswith('"Очень Длинное Название"')


def test_one_source():
    p = protocols.parse(ONE_SOURCE)
    assert p.kind == "one_source"
    [lot], [bid] = p.lots, p.bids
    assert lot.lot_number == "900003-ОИ2" and lot.winner_id == "050540000003"
    assert lot.planned_total == Decimal("195000") and bid.total == Decimal("190000")


def test_person_or_company():
    assert protocols.is_person("900101300001")       # IIN, born 1990-01-01
    assert not protocols.is_person("230540000002")   # BIN


def test_result_tabs():
    [lot] = results.parse_winners((FIX / "announce_winners.html").read_text())
    assert lot.lot_id == 44073530 and lot.status == "Закупка состоялась"
    assert lot.winner_bin == "050540001748" and lot.second_bin is None
    [c] = results.parse_contracts((FIX / "announce_contracts.html").read_text())
    assert c.lot_number == "83848478-ОИ2" and c.amount == Decimal("195000.00") and c.supplier_role == "Победитель"
    [p] = results.parse_protocols((FIX / "announce_protocols.html").read_text())
    assert p.kind == "Протокол итогов" and p.url.startswith("https://v3bl.goszakup.gov.kz/")


def test_protocol_panels_found_by_header_and_authors_dropped():
    page = """<div class="tab-content"><div class="panel-heading"><b>Протокол обсуждения документации</b></div>
    <table><tr><th>Документ</th><th>Автор</th><th>Организация</th><th>Дата создания</th><th>Подпись</th></tr>
    <tr><td>prot_pod_1.pdf</td><td>Иванов Иван Иванович</td><td>ГУ "Школа"</td><td>2026-12-09 19:10:44</td><td></td></tr>
    <tr><td></td><td></td><td></td><td></td><td></td></tr></table></div>Main content end"""
    [p] = results.parse_protocols(page)
    assert (p.kind, p.number, p.published_at) == ("Протокол обсуждения документации", "prot_pod_1.pdf",
                                                 "2026-12-09 19:10:44")
    assert "Иванов" not in repr(p)

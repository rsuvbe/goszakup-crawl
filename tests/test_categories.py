import pytest

from goszakup_crawl.categories import LABELS, classify, is_it, primary


@pytest.mark.parametrize("title, expected", [
    ("Ноутбук согласно технической спецификации", "it"),
    ("Приобретение МФУ и картриджей", "it"),
    ("Компьютерлік техника сатып алу", "it"),
    ("Закуп ультразвукового датчика для фетального монитора Philips Avalon", "medical"),
    ("Приобретение медикаментов (экономия)", "medical"),
    ("Топливо дизельное в талонах (зимнее)", "fuel"),
    ("Приобретение продуктов питания на 2027 год: Овощи", "food"),
    ("Шины автомобильные (зимние и летние)", "vehicles"),
    ("Работы по зимнему содержанию автомобильных дорог", "construction"),
    ("Услуги по вывозу ТБО", "services"),
    ("Услуги по доступу к Интернету на 2027 год", "telecom"),
    ("Подписка на газеты, журналы на 2027 год", "media"),
    ("Кресло для руководителя (ВКО)", "furniture"),
    ("Закупки согласно технической спецификации", "other"),
    ("Государственная закупка для КГП на праве хозяйственного ведения", "other"),
])
def test_primary(title, expected):
    assert primary(title) == expected


def test_multiple_categories_primary_first():
    cats = classify("Ремонт компьютеров и установка видеонаблюдения")
    assert cats[0] == "it" and "security" in cats


def test_is_it_uses_primary():
    assert is_it("Приобретение ноутбуков")
    assert not is_it("Услуги мониторинга транспорта")
    assert not is_it("Продукты питания")


def test_every_category_has_a_label():
    assert "other" in LABELS and len(LABELS) >= 15

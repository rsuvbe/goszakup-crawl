from goszakup_crawl.redact import redact


def test_masks_email_and_phones():
    text = "Контакт: ivanov.a@mail.ru, тел. +7 (701) 123-45-67 или 87172735515"
    assert redact(text) == "Контакт: [email], тел. [телефон] или [телефон]"


def test_masks_iin_keeps_bin():
    # IIN: born 1990-05-14, century digit 3; BIN: 5th digit 4 = legal entity
    assert redact("ИИН 900514300123") == "ИИН [ИИН]"
    assert redact("БИН 120340014579 ГКП") == "БИН 120340014579 ГКП"


def test_leaves_specs_alone():
    text = "Процессор: не менее 8 ядер, ОЗУ 32 ГБ, диагональ 15,6, цена 450000.00"
    assert redact(text) == text

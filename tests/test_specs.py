from goszakup_crawl.specs import SPEC_RE, filename


def test_filename_utf8_sent_as_latin1():
    raw = 'attachment; filename="ТБО ТЕХ СПЕЦ.xlsx"'.encode("utf-8").decode("latin-1")
    assert filename({"Content-Disposition": raw}, "x") == "ТБО ТЕХ СПЕЦ.xlsx"


def test_filename_underscore_percent_encoding():
    raw = 'attachment; filename="_D0_A0_D0_BE_D0_BB_D0_BB-_D2_9B_D0_B0__D1_82_D0_B5.docx"'
    assert filename({"Content-Disposition": raw}, "x") == "Ролл-қа_те.docx"


def test_filename_fallback_and_plain():
    assert filename({}, "230661121") == "230661121"
    raw = 'attachment; filename="techspec_18063149_44076526.pdf"'
    assert filename({"Content-Disposition": raw}, "x") == "techspec_18063149_44076526.pdf"


def test_spec_group_names_ru_and_kz():
    for name in ["Техническая спецификация", "Техническое задание(Приложение 3)", "Техникалық ерекшелік"]:
        assert SPEC_RE.search(name)
    for name in ["Проект договора об электронных закупках", "Конкурсная документация"]:
        assert not SPEC_RE.search(name)


def test_key_containers_are_not_specs():
    from goszakup_crawl.specs import is_key_file
    assert is_key_file("GOST512_61116fa36e47e733a73920f4ca4c5ccb328683c8.p12")
    assert is_key_file("key.PFX") and is_key_file("cert.cer ")
    assert not is_key_file("ТС ноутбук.pdf") and not is_key_file("p12_spec.docx")

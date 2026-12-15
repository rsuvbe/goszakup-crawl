import docx
import openpyxl

from goszakup_crawl.extract import detect_format, detect_language, extract

RU = "Поставщик обязан поставить ноутбуки в количестве тридцати штук в течение двадцати дней. " * 3
KK = "Өнім беруші ноутбуктерді жиырма күн ішінде отыз дана мөлшерінде жеткізуге міндетті. " * 3


def test_detect_language():
    assert detect_language(RU) == "ru"
    assert detect_language(KK) == "kk"
    assert detect_language("короткий") is None


def test_docx_keeps_paragraphs_and_table_rows(tmp_path):
    d = docx.Document()
    d.add_paragraph("Техническая спецификация")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Параметр", "Требование"
    t.cell(1, 0).text, t.cell(1, 1).text = "Диагональ", "не менее 15,6 дюйма"
    d.add_paragraph("Срок поставки: 20 дней")
    path = tmp_path / "no_extension"  # portal names lie, detection goes by content
    d.save(path)

    doc = extract(path)
    assert doc.fmt == "docx" and doc.error is None
    lines = doc.text.splitlines()
    assert lines == ["Техническая спецификация", "Параметр | Требование",
                     "Диагональ | не менее 15,6 дюйма", "Срок поставки: 20 дней"]


def test_xlsx_rows(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "ТС"
    ws.append(["Наименование", None, "Кол-во"])
    ws.append(["Ноутбук", None, 30])
    path = tmp_path / "spec.bin"
    wb.save(path)

    doc = extract(path)
    assert doc.fmt == "xlsx"
    assert doc.text == "[лист ТС]\nНаименование | Кол-во\nНоутбук | 30"


def test_unknown_and_legacy_formats(tmp_path):
    ole = tmp_path / "old.doc"
    ole.write_bytes(b"\xd0\xcf\x11\xe0" + b"\0" * 100)
    assert detect_format(ole) == "ole"
    doc = extract(ole)
    assert doc.error == "unsupported format: ole" and doc.text == ""

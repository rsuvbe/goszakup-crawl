import shutil
import subprocess
import zipfile

import docx
import openpyxl
import pytest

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


def test_unknown_and_broken_legacy_formats(tmp_path):
    ole = tmp_path / "old.doc"
    ole.write_bytes(b"\xd0\xcf\x11\xe0" + b"\0" * 100)   # OLE header, nothing inside
    assert detect_format(ole) == "ole"
    doc = extract(ole)
    assert doc.error and doc.text == ""                  # reported, not raised
    junk = tmp_path / "x.bin"
    junk.write_bytes(b"GOST512 key")
    assert extract(junk).error == "unsupported format: unknown"


def _docx(path, text):
    d = docx.Document()
    d.add_paragraph(text)
    d.save(path)
    return path


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not installed")
def test_legacy_doc_converted(tmp_path):
    src = _docx(tmp_path / "spec.docx", "Ноутбук: оперативная память не менее 16 ГБ")
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/p", "--headless", "--convert-to",
                    "doc", "--outdir", str(tmp_path / "out"), str(src)], capture_output=True, timeout=180)
    old = tmp_path / "out" / "spec.doc"
    assert detect_format(old) == "ole"
    doc = extract(old)
    assert doc.error is None and doc.fmt == "doc" and "16 ГБ" in doc.text


def test_zip_archive_extracts_members(tmp_path):
    a = _docx(tmp_path / "a.docx", "Техническая спецификация: картриджи")
    z = tmp_path / "ts.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.write(a, "папка/a.docx")
        f.writestr("readme.bin", b"junk")
    doc = extract(z)
    assert doc.fmt == "zip" and "[файл папка/a.docx]" in doc.text and "картриджи" in doc.text


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract not installed")
def test_scanned_pdf_ocr(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    font = next((f for f in ("/usr/share/fonts/google-noto/NotoSans-Regular.ttf",
                             "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf") if shutil.os.path.exists(f)), None)
    if font is None:
        pytest.skip("no Cyrillic font for the test image")
    img = Image.new("RGB", (1700, 600), "white")
    ImageDraw.Draw(img).text((80, 200), "Гарантийный срок 12 месяцев", fill="black",
                             font=ImageFont.truetype(font, 64))
    pdf = tmp_path / "scan.pdf"
    img.save(pdf, resolution=150)
    plain = extract(pdf)
    assert plain.needs_ocr and not plain.ocr            # no text layer → flagged only
    doc = extract(pdf, ocr=True)
    assert doc.ocr and not doc.needs_ocr and "Гарантийный" in doc.text and "12" in doc.text

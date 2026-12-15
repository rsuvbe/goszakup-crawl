"""Extract plain text from tech-spec files: PDF, DOCX, XLSX.

Tables matter in tech specs (item / characteristics / quantity), so table rows
are kept as " | "-separated lines instead of being flattened.

A PDF page with almost no text is most likely a scan; such documents are
flagged with needs_ocr=True so OCR can be added later only where needed.
"""
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import docx
import openpyxl
import pdfplumber

KAZAKH_LETTERS = re.compile(r"[әғқңөұүһіӘҒҚҢӨҰҮҺІ]")
CYRILLIC = re.compile(r"[а-яА-ЯёЁәғқңөұүһіӘҒҚҢӨҰҮҺІ]")

SCAN_CHARS_PER_PAGE = 40  # fewer extracted chars than this on average -> probably a scan


@dataclass
class Extracted:
    path: Path
    fmt: str
    text: str
    pages: int | None = None
    needs_ocr: bool = False
    error: str | None = None

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def language(self) -> str | None:
        return detect_language(self.text)


def detect_language(text: str) -> str | None:
    """'kk' or 'ru' by the share of Kazakh-only letters among Cyrillic ones.

    Russian text has none of them; Kazakh prose has several percent.
    Mixed documents (Kazakh header, Russian body) come out as whichever dominates.
    """
    cyr = len(CYRILLIC.findall(text))
    if cyr < 50:
        return None
    return "kk" if len(KAZAKH_LETTERS.findall(text)) / cyr > 0.015 else "ru"


def _clean(cell) -> str:
    return " ".join(str(cell).split()) if cell is not None else ""


def _row(cells) -> str:
    values = [_clean(c) for c in cells]
    return " | ".join(v for v in values if v)


def detect_format(path: Path) -> str:
    """Detect by content, not by name: portal file names are often wrong or missing."""
    head = path.read_bytes()[:8]
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK"):
        try:
            names = zipfile.ZipFile(path).namelist()
        except zipfile.BadZipFile:
            return "unknown"
        if any(n.startswith("word/") for n in names):
            return "docx"
        if any(n.startswith("xl/") for n in names):
            return "xlsx"
        return "zip"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "ole"  # legacy .doc / .xls
    return "unknown"


def extract_pdf(path: Path) -> Extracted:
    parts = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            parts.append(f"[стр. {i}]\n{page.extract_text() or ''}")
        pages = len(pdf.pages)
    text = "\n\n".join(parts)
    body_chars = sum(len(p.split("\n", 1)[1]) if "\n" in p else 0 for p in parts)
    return Extracted(path, "pdf", text, pages, needs_ocr=pages > 0 and body_chars / pages < SCAN_CHARS_PER_PAGE)


def extract_docx(path: Path) -> Extracted:
    document = docx.Document(str(path))
    parts = []
    # walk the body in order so tables stay next to the paragraphs around them
    for block in document.element.body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = "".join(t.text or "" for t in block.iter() if t.tag.endswith("}t"))
            if text.strip():
                parts.append(text.strip())
        elif tag == "tbl":
            table = docx.table.Table(block, document)
            for row in table.rows:
                line = _row(dict.fromkeys(c.text for c in row.cells))  # merged cells repeat
                if line:
                    parts.append(line)
    return Extracted(path, "docx", "\n".join(parts))


def extract_xlsx(path: Path) -> Extracted:
    # a file object, because openpyxl rejects paths without an .xlsx extension
    with path.open("rb") as f:
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        parts = []
        for ws in wb.worksheets:
            rows = [line for r in ws.iter_rows(values_only=True) if (line := _row(r))]
            if rows:
                parts.append(f"[лист {ws.title}]\n" + "\n".join(rows))
        wb.close()
    return Extracted(path, "xlsx", "\n\n".join(parts))


EXTRACTORS = {"pdf": extract_pdf, "docx": extract_docx, "xlsx": extract_xlsx}


def extract(path: Path) -> Extracted:
    fmt = detect_format(path)
    fn = EXTRACTORS.get(fmt)
    if fn is None:
        return Extracted(path, fmt, "", error=f"unsupported format: {fmt}")
    try:
        return fn(path)
    except Exception as e:  # a broken file must not stop a batch
        return Extracted(path, fmt, "", error=f"{type(e).__name__}: {e}")

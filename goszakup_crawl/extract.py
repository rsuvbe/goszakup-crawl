"""Extract plain text from tech-spec files: PDF, DOCX, XLSX.

Tables matter in tech specs (item / characteristics / quantity), so table rows
are kept as " | "-separated lines instead of being flattened.

A PDF page with almost no text is most likely a scan; such documents are
flagged with needs_ocr=True. extract(path, ocr=True) then reads them with
Tesseract (rus+kaz) — opt-in, because OCR is slow and the hourly crawl must stay
light. Legacy .doc/.xls are converted with LibreOffice; .zip/.rar archives are
unpacked and every supported file inside is extracted.
"""
import re
import shutil
import subprocess
import tempfile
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
    ocr: bool = False             # text came from OCR (may contain recognition errors)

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
    if head.startswith(b"Rar!"):
        return "rar"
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

OCR_LANGS = "rus+kaz"
OCR_DPI = 300
ARCHIVE_MAX_FILES = 40
ARCHIVE_MAX_BYTES = 200 * 2 ** 20


def ocr_pdf(path: Path) -> Extracted:
    """Scanned PDF → text with Tesseract, page by page (pages rendered at 300 dpi)."""
    if not shutil.which("tesseract"):
        raise RuntimeError("tesseract is not installed")
    parts = []
    with pdfplumber.open(path) as pdf, tempfile.TemporaryDirectory() as tmp:
        for i, page in enumerate(pdf.pages, 1):
            png = Path(tmp) / f"p{i}.png"
            page.to_image(resolution=OCR_DPI).save(png)
            out = subprocess.run(["tesseract", str(png), "-", "-l", OCR_LANGS, "--psm", "3"],
                                 capture_output=True, text=True, timeout=300)
            parts.append(f"[стр. {i}, OCR]\n{out.stdout.strip()}")
        pages = len(pdf.pages)
    return Extracted(path, "pdf", "\n\n".join(parts), pages, needs_ocr=False, ocr=True)


def _looks_like_text(text: str) -> bool:
    """LibreOffice imports a file it cannot parse as plain text: binary junk comes back
    as "Ð…####". Real documents are mostly letters and digits."""
    chars = [c for c in text if not c.isspace()]
    if len(chars) < 20 or "#####" in text:
        return False
    mojibake = sum("\u00c0" <= c <= "\u00ff" for c in chars)   # "Ð", "Ï": bytes read as Latin-1
    return sum(c.isalnum() for c in chars) / len(chars) > 0.5 and mojibake / len(chars) < 0.2


def extract_ole(path: Path) -> Extracted:
    """Legacy .doc / .xls (Word/Excel 97–2003) → .docx / .xlsx with LibreOffice, then as usual.
    A throwaway LibreOffice profile; headless conversion does not run macros."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice is not installed")
    order = ["xlsx", "docx"] if path.suffix.lower() in (".xls", ".xlt") else ["docx", "xlsx"]
    with tempfile.TemporaryDirectory() as tmp:
        for target in order:
            subprocess.run([soffice, f"-env:UserInstallation=file://{tmp}/profile", "--headless",
                            "--convert-to", target, "--outdir", tmp, str(path)],
                           capture_output=True, timeout=180)
            converted = next(Path(tmp).glob(f"*.{target}"), None)
            if converted and detect_format(converted) == target:
                doc = EXTRACTORS[target](converted)
                if _looks_like_text(doc.text):
                    return Extracted(path, "doc" if target == "docx" else "xls", doc.text)
    raise RuntimeError("LibreOffice could not convert the file")


def extract_archive(path: Path, fmt: str, ocr: bool = False) -> Extracted:
    """.zip / .rar: every supported file inside, each under a "[файл …]" header."""
    with tempfile.TemporaryDirectory() as tmp:
        if fmt == "zip":
            with zipfile.ZipFile(path) as z:
                members = [m for m in z.infolist() if not m.is_dir()][:ARCHIVE_MAX_FILES]
                if sum(m.file_size for m in members) > ARCHIVE_MAX_BYTES:
                    raise RuntimeError("archive too large")
                for m in members:
                    z.extract(m, tmp)
        else:
            if not shutil.which("unar"):
                raise RuntimeError("unar is not installed")
            subprocess.run(["unar", "-q", "-f", "-o", tmp, str(path)], capture_output=True, timeout=180)
        files = sorted(f for f in Path(tmp).rglob("*") if f.is_file())[:ARCHIVE_MAX_FILES]
        if sum(f.stat().st_size for f in files) > ARCHIVE_MAX_BYTES:
            raise RuntimeError("archive too large")
        parts = []
        for f in files:
            inner = extract(f, ocr=ocr, _depth=1)
            if inner.text.strip():
                parts.append(f"[файл {f.relative_to(tmp)}]\n{inner.text}")
        return Extracted(path, fmt, "\n\n".join(parts))


def extract(path: Path, ocr: bool = False, _depth: int = 0) -> Extracted:
    fmt = detect_format(path)
    try:
        if fmt in EXTRACTORS:
            doc = EXTRACTORS[fmt](path)
            if fmt == "pdf" and doc.needs_ocr and ocr:
                doc = ocr_pdf(path)
            return doc
        if fmt == "ole":
            return extract_ole(path)
        if fmt in ("zip", "rar") and _depth == 0:  # no archives inside archives
            return extract_archive(path, fmt, ocr)
    except Exception as e:  # a broken file must not stop a batch
        return Extracted(path, fmt, "", error=f"{type(e).__name__}: {e}")
    return Extracted(path, fmt, "", error=f"unsupported format: {fmt}")

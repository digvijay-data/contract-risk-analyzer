"""Load contract documents and split them into clauses."""

from __future__ import annotations

import io
import re
from pathlib import Path

from .models import Clause

# "1.", "1)", "4.2", "12.3.1" at the start of a line, or "Section 5" / "Article IV".
_NUMBERED = re.compile(
    r"^[ \t]*(?:(?:section|clause|article)\s+)?"
    r"(?P<num>\d{1,2}(?:\.\d{1,2}){0,3}|[IVXLC]{1,6})[.)]?[ \t]+(?P<rest>\S.*)$",
    re.IGNORECASE | re.MULTILINE,
)
# Heading at the start of a section: an ALL-CAPS run, or a short title ending in a period.
_CAPS_HEADING = re.compile(r"^(?P<h>[A-Z][A-Z0-9 &,'/\-]{2,80}?)(?:[.:]\s+|\s*$)")
_TITLE_HEADING = re.compile(r"^(?P<h>[A-Z][A-Za-z&,'/\- ]{2,60}?)\.\s+(?=[A-Z\"(])")


# A page with less text than this is treated as a scan.
_MIN_PAGE_CHARS = 25
_OCR_DPI = 300


class ScannedPDFError(ValueError):
    """The PDF is a scan and the OCR tools needed to read it aren't available."""


def _ocr_pages(data: bytes, pages: list[int]) -> dict[int, str]:
    """Read scanned pages with Tesseract. Page number -> text."""
    try:
        import pypdfium2
        import pytesseract

        pytesseract.get_tesseract_version()
    except Exception as exc:  # package missing, or the tesseract program isn't installed
        raise ScannedPDFError(
            f"{len(pages)} page(s) of this PDF are scanned images. Install Tesseract to read them "
            "(apt install tesseract-ocr, brew install tesseract, or the Windows installer), or upload "
            "a Word or text version."
        ) from exc
    document = pypdfium2.PdfDocument(data)
    try:
        return {
            n: pytesseract.image_to_string(document[n].render(scale=_OCR_DPI / 72, grayscale=True).to_pil())
            for n in pages
        }
    finally:
        document.close()


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    pages = [page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages]
    scanned = [n for n, text in enumerate(pages) if len(text.strip()) < _MIN_PAGE_CHARS]
    # Without OCR, a stray blank page is fine but a mostly scanned contract must not pass as "no risks".
    if scanned:
        try:
            for n, text in _ocr_pages(data, scanned).items():
                pages[n] = text
        except ScannedPDFError:
            if len(scanned) * 2 >= len(pages):
                raise
    return "\n".join(pages)


def _docx_text(data: bytes) -> str:
    """Paragraphs and tables in reading order (fees and milestones often sit in a table)."""
    import docx
    from docx.table import Table

    lines = []
    for block in docx.Document(io.BytesIO(data)).iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = list(dict.fromkeys(cell.text.strip() for cell in row.cells))  # merged cells repeat
                lines.append(" | ".join(c for c in cells if c))
        else:
            lines.append(block.text)
    return "\n".join(lines)


def load_text(source: str | Path | bytes, filename: str | None = None) -> str:
    """Return plain text from a .txt/.md/.pdf/.docx path or raw bytes.

    Scanned PDF pages are read with OCR.

    ``filename`` is required when ``source`` is bytes so the format can be inferred.
    """
    if isinstance(source, (str, Path)) and not isinstance(source, bytes):
        path = Path(source)
        data = path.read_bytes()
        filename = filename or path.name
    else:
        data = source
    suffix = Path(filename or "").suffix.lower()

    if suffix == ".pdf":
        text = _pdf_text(data)
    elif suffix == ".docx":
        text = _docx_text(data)
    else:
        text = data.decode("utf-8", errors="replace")
    return normalize(text)


def normalize(text: str) -> str:
    """Normalise whitespace and typographic quotes so regexes behave predictably."""
    replacements = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " "}
    for old, new in replacements.items():
        text = text.replace(old, new)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _split_heading(rest: str) -> tuple[str | None, str]:
    """Separate a leading heading ('PAYMENT' or 'Fees and Payment.') from the body."""
    for pattern in (_CAPS_HEADING, _TITLE_HEADING):
        match = pattern.match(rest)
        if match:
            heading = match.group("h").strip(" .:")
            # A single capitalised word followed by body text is a sentence, not a heading.
            if pattern is _CAPS_HEADING and not heading.isupper():
                continue
            return heading, rest[match.end():].strip()
    return None, rest.strip()


def split_clauses(text: str) -> list[Clause]:
    """Split a contract into clauses on numbered section markers.

    Text before the first numbered section becomes a 'Preamble' clause. When no numbering
    is found the document is split into paragraphs instead.
    """
    matches = list(_NUMBERED.finditer(text))
    clauses: list[Clause] = []

    if not matches:
        offset = 0
        for i, para in enumerate(p for p in re.split(r"\n\s*\n", text) if p.strip()):
            start = text.find(para, offset)
            offset = start + len(para)
            clauses.append(Clause(i, None, None, para.strip(), start, offset))
        return clauses

    preamble = text[: matches[0].start()].strip()
    if preamble:
        clauses.append(Clause(0, None, "Preamble", preamble, 0, matches[0].start()))

    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[match.start():end].strip()
        first_line_rest = match.group("rest")
        remainder = block[block.find(first_line_rest) + len(first_line_rest):]
        heading, first_body = _split_heading(first_line_rest)
        body = (first_body + remainder).strip()
        clauses.append(
            Clause(
                index=len(clauses),
                number=match.group("num"),
                heading=heading,
                text=body or block,
                start=match.start(),
                end=end,
            )
        )
    return clauses

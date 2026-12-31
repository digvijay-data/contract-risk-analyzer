import io
import shutil

import docx
import pytest
from PIL import Image, ImageDraw, ImageFont

from contract_risk.parser import ScannedPDFError, load_text, normalize, split_clauses

CONTRACT = """SERVICE AGREEMENT

This Agreement is made between A Ltd and B.

1. PAYMENT
Client shall pay within 30 days.

2. Termination. Either party may terminate on notice.

3) CONFIDENTIALITY: Each party keeps secrets.
"""


def test_split_numbered_clauses_with_preamble():
    clauses = split_clauses(normalize(CONTRACT))
    assert [c.number for c in clauses] == [None, "1", "2", "3"]
    assert clauses[0].heading == "Preamble"
    assert clauses[1].heading == "PAYMENT"
    assert clauses[1].text == "Client shall pay within 30 days."
    assert clauses[2].heading == "Termination"
    assert clauses[3].heading == "CONFIDENTIALITY"


def test_split_without_numbering_falls_back_to_paragraphs():
    clauses = split_clauses("First paragraph.\n\nSecond paragraph.")
    assert [c.text for c in clauses] == ["First paragraph.", "Second paragraph."]


def test_normalize_quotes_and_whitespace():
    assert normalize("\u201cHi\u201d   it\u2019s\r\n\n\n\nok") == "\"Hi\" it's\n\nok"


def test_load_docx_bytes():
    document = docx.Document()
    document.add_paragraph("1. PAYMENT")
    document.add_paragraph("Client shall pay within 90 days.")
    buffer = io.BytesIO()
    document.save(buffer)
    text = load_text(buffer.getvalue(), filename="contract.docx")
    assert "within 90 days" in text


def test_load_txt_path(samples_dir):
    text = load_text(samples_dir / "mutual_nda.txt")
    assert text.startswith("MUTUAL NON-DISCLOSURE AGREEMENT")


def test_docx_tables_are_read_in_order():
    document = docx.Document()
    document.add_paragraph("1. FEES")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Final milestone", "Payable within 90 days"
    document.add_paragraph("2. TERM")
    buffer = io.BytesIO()
    document.save(buffer)
    text = load_text(buffer.getvalue(), filename="contract.docx")
    assert text.index("FEES") < text.index("Final milestone | Payable within 90 days") < text.index("TERM")


def _scan(lines: list[str]) -> bytes:
    page = Image.new("RGB", (1700, 2200), "white")
    draw = ImageDraw.Draw(page)
    for i, line in enumerate(lines):
        draw.text((150, 150 + i * 60), line, fill="black", font=ImageFont.load_default(size=34))
    buffer = io.BytesIO()
    page.save(buffer, "PDF", resolution=200)
    return buffer.getvalue()


@pytest.mark.skipif(not shutil.which("tesseract"), reason="needs the tesseract program")
def test_scanned_pdf_is_read_with_ocr():
    text = load_text(_scan(["1. PAYMENT", "Client shall pay each invoice within 90 days."]), filename="scan.pdf")
    assert "within 90 days" in text


def test_scanned_pdf_without_ocr_is_an_error_not_an_empty_report(monkeypatch):
    monkeypatch.setattr("pytesseract.get_tesseract_version", lambda: (_ for _ in ()).throw(OSError("missing")))
    with pytest.raises(ScannedPDFError, match="Install Tesseract"):
        load_text(_scan(["1. PAYMENT"]), filename="scan.pdf")

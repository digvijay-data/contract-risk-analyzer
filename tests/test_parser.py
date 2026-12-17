import io

import docx

from contract_risk.parser import load_text, normalize, split_clauses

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

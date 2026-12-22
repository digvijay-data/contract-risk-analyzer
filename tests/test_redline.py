import io

import docx
from docx.oxml.ns import qn

from contract_risk import analyze_file, analyze_text
from contract_risk.redline import redline_docx


def tracked(data: bytes) -> tuple[str, str]:
    body = docx.Document(io.BytesIO(data)).element.body
    deleted = "".join(t.text for t in body.iter(qn("w:delText")))
    inserted = "".join(t.text for ins in body.iter(qn("w:ins")) for t in ins.iter(qn("w:t")))
    return deleted, inserted


def test_text_contract_gets_tracked_changes(samples_dir):
    report = analyze_file(samples_dir / "freelance_web_dev_risky.txt")
    data, counts = redline_docx(report)
    deleted, inserted = tracked(data)
    assert counts["replaced"] >= 10 and counts["unplaced"] == 0
    assert "unlimited" in deleted
    assert "aggregate liability shall not exceed" in inserted


def test_original_docx_keeps_text_and_formatting():
    source = docx.Document()
    p = source.add_paragraph("1. PAYMENT. The fee is INR 50,000. ")
    p.add_run("Client shall pay invoices within ")
    p.add_run("ninety (90) days").bold = True
    p.add_run(" of receipt\u00a0 of the invoice. Work starts on Monday.")
    buffer = io.BytesIO()
    source.save(buffer)
    text = "\n".join(x.text for x in source.paragraphs)
    data, counts = redline_docx(analyze_text(text), buffer.getvalue())
    deleted, inserted = tracked(data)
    assert counts["replaced"] == 1
    assert deleted == "Client shall pay invoices within ninety (90) days of receipt\u00a0 of the invoice."
    assert "within fifteen (15) days" in inserted
    out = docx.Document(io.BytesIO(data))
    assert out.paragraphs[0].text.startswith("1. PAYMENT. The fee is INR 50,000.")
    assert "Work starts on Monday." in out.paragraphs[0].text
    bold = [r for r in out.element.body.iter(qn("w:del")) if r.find(".//" + qn("w:b")) is not None]
    assert len(bold) == 1


def test_fair_contract_has_no_replacements(samples_dir):
    _, counts = redline_docx(analyze_file(samples_dir / "mutual_nda.txt"))
    assert counts["replaced"] == 0

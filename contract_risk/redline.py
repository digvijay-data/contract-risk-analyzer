"""Export suggested changes as real Word tracked changes.

The other side opens the file in Word (or Google Docs / LibreOffice) and accepts or rejects each
edit. For a .docx upload the edits go into the original document, keeping its formatting; for
PDF or text input a clean document is built from the parsed clauses first.
"""

from __future__ import annotations

import copy
import io
from datetime import datetime, timezone

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .models import Finding
from .parser import normalize

AUTHOR = "Contract Risk Analyzer"


class _Tracker:
    """Creates w:ins / w:del elements with unique ids."""

    def __init__(self, author: str, document):
        self.author = author
        self.date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        used = [int(i) for i in document.element.xpath("//w:ins/@w:id | //w:del/@w:id") if i.isdigit()]
        self.next_id = max(used, default=0) + 1

    def element(self, tag: str):
        el = OxmlElement(tag)
        el.set(qn("w:id"), str(self.next_id))
        el.set(qn("w:author"), self.author)
        el.set(qn("w:date"), self.date)
        self.next_id += 1
        return el

    def insertion(self, text: str, run_properties=None):
        ins = self.element("w:ins")
        run = OxmlElement("w:r")
        if run_properties is not None:
            run.append(copy.deepcopy(run_properties))
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = text
        run.append(t)
        ins.append(run)
        return ins


def _split_run(run, at: int) -> None:
    """Split a run in two at character ``at``, keeping its formatting."""
    twin = copy.deepcopy(run._r)
    text = run.text
    run.text = text[:at]
    run._r.addnext(twin)
    docx.text.run.Run(twin, run._parent).text = text[at:]


def _locate(paragraph_text: str, evidence: str) -> tuple[int, int] | None:
    """Find ``evidence`` (from normalised text) in the original paragraph text."""
    chars, index = [], []
    for i, ch in enumerate(paragraph_text):
        ch = normalize(f"x{ch}x")[1:-1]  # quote and nbsp folding, one character at a time
        if ch == " " and chars and chars[-1] == " ":
            continue
        for c in ch:
            chars.append(" " if c in "\n\t" else c)
            index.append(i)
    haystack = "".join(chars)
    needle = " ".join(evidence.split())
    pos = haystack.find(needle)
    if pos < 0:
        return None
    return index[pos], index[pos + len(needle) - 1] + 1


def _replace_tracked(paragraph, span: tuple[int, int], new_texts: list[str], tracker: _Tracker) -> bool:
    start, end = span
    for boundary in (start, end):
        offset = 0
        for run in paragraph.runs:
            length = len(run.text)
            if offset < boundary < offset + length:
                _split_run(run, boundary - offset)
                break
            offset += length
    offset, targets = 0, []
    for run in paragraph.runs:
        length = len(run.text)
        if length and start <= offset and offset + length <= end:
            targets.append(run)
        offset += length
    if not targets:
        return False
    properties = targets[-1]._r.rPr
    last = None
    for run in targets:
        deletion = tracker.element("w:del")
        run._r.addprevious(deletion)
        deletion.append(run._r)
        for t in run._r.findall(qn("w:t")):
            t.tag = qn("w:delText")
            t.set(qn("xml:space"), "preserve")
        last = deletion
    for text in reversed(new_texts):
        last.addnext(tracker.insertion(f" {text}", properties))
    return True


def _append_paragraph(document, text: str, tracker: _Tracker) -> None:
    paragraph = document.add_paragraph()
    p_pr = paragraph._p.get_or_add_pPr()
    r_pr = OxmlElement("w:rPr")
    r_pr.append(tracker.element("w:ins"))  # the paragraph mark itself is an insertion
    p_pr.append(r_pr)
    paragraph._p.append(tracker.insertion(text))


def _document_from_clauses(report):
    document = docx.Document()
    for clause in report.clauses:
        if clause.heading and clause.heading != "Preamble":
            number = f"{clause.number}. " if clause.number else ""
            document.add_heading(f"{number}{clause.heading}", level=2)
            body = clause.text
        else:
            body = f"{clause.number}. {clause.text}" if clause.number else clause.text
        for block in body.split("\n\n"):
            if block.strip():
                document.add_paragraph(" ".join(block.split()))
    return document


def _paragraphs(document):
    yield from document.paragraphs
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def redline_docx(report, original: bytes | None = None, author: str = AUTHOR) -> tuple[bytes, dict[str, int]]:
    """Return (docx bytes, counts) with every suggested wording as a tracked change.

    Counts: ``replaced`` edits made in place, ``added`` new clauses for missing protections and
    ``unplaced`` suggestions whose sentence couldn't be located, listed at the end of the document.
    """
    document = docx.Document(io.BytesIO(original)) if original else _document_from_clauses(report)
    tracker = _Tracker(author, document)

    by_evidence: dict[str, list[Finding]] = {}
    additions: list[Finding] = []
    for f in report.findings:
        if not f.suggested_redline:
            continue
        if f.evidence:
            by_evidence.setdefault(f.evidence, []).append(f)
        else:
            additions.append(f)

    counts = {"replaced": 0, "added": 0, "unplaced": 0}
    unplaced: list[Finding] = []
    for evidence, group in by_evidence.items():
        texts = list(dict.fromkeys(f.suggested_redline for f in group))
        for paragraph in _paragraphs(document):
            span = _locate("".join(r.text for r in paragraph.runs), evidence)
            if span and _replace_tracked(paragraph, span, texts, tracker):
                counts["replaced"] += 1
                break
        else:
            unplaced += group

    if additions or unplaced:
        _append_paragraph(document, "Proposed additional terms", tracker)
        for f in additions + unplaced:
            _append_paragraph(document, f"{f.title}: {f.suggested_redline}", tracker)
    counts["added"], counts["unplaced"] = len(additions), len(unplaced)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue(), counts

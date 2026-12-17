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


def load_text(source: str | Path | bytes, filename: str | None = None) -> str:
    """Return plain text from a .txt/.md/.pdf/.docx path or raw bytes.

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
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif suffix == ".docx":
        import docx

        document = docx.Document(io.BytesIO(data))
        text = "\n".join(p.text for p in document.paragraphs)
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

"""Regex-based extraction of key contract facts (parties, dates, money, durations)."""

from __future__ import annotations

import re

from .models import ContractEntities

_WORD_NUMBERS = {
    "twenty": 20, "forty": 40, "fifty": 50, "hundred": 100,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14,
    "fifteen": 15, "thirty": 30, "sixty": 60, "ninety": 90,
}
_WORD = "|".join(sorted(_WORD_NUMBERS, key=len, reverse=True)) + "|hundred|twenty|forty|fifty"
_NUM = rf"(?:\d{{1,3}}|(?:{_WORD})(?:[\s-]+(?:and[\s-]+)?(?:{_WORD}))*)(?:\s*\(\d{{1,3}}\))?"
_UNIT = r"(?:day|week|month|year)s?"

DURATION_RE = re.compile(rf"\b(?P<n>{_NUM})\s*(?P<unit>{_UNIT})\b", re.IGNORECASE)
MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|November|December"
)
DATE_RE = re.compile(
    rf"\b(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{MONTHS}),?\s+\d{{4}}|(?:{MONTHS})\s+\d{{1,2}},\s+\d{{4}}"
    r"|\d{4}-\d{2}-\d{2})\b"
)
AMOUNT_RE = re.compile(
    r"(?:(?:INR|Rs\.?|₹|USD|US\$|\$|EUR|€|GBP|£)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:lakh|crore|million|k))?)",
    re.IGNORECASE,
)
PARTY_RE = re.compile(
    r"between\s+(?P<a>[^()\n]+?)\s*(?:\(\"?[^)]*\"?\))?\s+and\s+(?P<b>[^()\n]+?)"
    r"(?=\s*\(|\.\s*(?:\n|$)|\s*$)",
    re.IGNORECASE,
)
_LAW_VERB = r"(?:govern\w*|constru\w*|interpret\w*|enforced|subject to|in accordance with|according to|under)"
_PLACE = r"(?P<law>[A-Z][A-Za-z.'\-]*(?:,? (?:of |and |the )*[A-Z][A-Za-z.'\-]*){0,5})"
# "governed by ... the laws of the State of X": the verb and "laws of" may sit a clause apart.
GOV_LAW_RE = re.compile(
    rf"(?i:{_LAW_VERB})[^;]{{0,220}}?\b(?i:laws?) (?i:and decisions )?(?i:of|in|in force in) (?i:the )?"
    rf"(?:(?i:state|commonwealth|province|republic) (?i:of) )?{_PLACE}"
)
# "The Laws of the State of X ... shall govern"
GOV_LAW_FRONT_RE = re.compile(
    rf"\b(?i:laws?) (?i:of) (?i:the )?(?:(?i:state|commonwealth|province|republic) (?i:of) )?{_PLACE}"
    r"[^;]{0,120}?(?i:shall|will) (?i:govern|apply|control)"
)
# "governed by English law", "under New York law"
GOV_LAW_ADJ_RE = re.compile(
    r"(?i:governed by|construed under|in accordance with|subject to) (?i:the )?"
    r"(?P<law>PRC|[A-Z][a-z]+(?: [A-Z][a-z]+)?) (?i:laws?)\b"
)
_LAW_ALIASES = {"english": "England", "indian": "India", "swiss": "Switzerland", "german": "Germany",
                "french": "France", "dutch": "Netherlands", "prc": "China",
                "federal republic of germany": "Germany", "people's republic of china": "China",
                "israeli": "Israel", "canadian": "Canada", "australian": "Australia"}
_NOT_A_PLACE = {"domiciliary", "selling", "territory", "client", "applicable",
                "federal", "such", "any", "bankruptcy", "securities", "copyright", "patent"}
PAYMENT_DAYS_RE = re.compile(
    rf"within\s+(?P<n>{_NUM})\s*days?|payable\s+(?:with)?in\s+(?P<m>{_NUM})\s*days?"
    r"|\bnet[\s-]?(?P<k>\d{1,3})\b",
    re.IGNORECASE,
)


def parse_number(token: str) -> int | None:
    """'90', 'ninety', 'three (3)' -> int."""
    token = token.strip().lower()
    paren = re.search(r"\((\d+)\)", token)
    if paren:
        return int(paren.group(1))
    words = [w for w in re.split(r"[\s-]+", token) if w and w != "and"]
    if not words:
        return None
    if words[0].isdigit():
        return int(words[0])
    total = 0
    for word in words:
        value = _WORD_NUMBERS.get(word)
        if value is None:
            break
        total = total * 100 if value == 100 else total + value
    return total or None


def duration_in_months(text: str) -> float | None:
    """Longest duration mentioned in ``text``, expressed in months."""
    best = None
    for m in DURATION_RE.finditer(text):
        n = parse_number(m.group("n"))
        if n is None:
            continue
        unit = m.group("unit").lower().rstrip("s")
        months = {"day": n / 30, "week": n / 4.345, "month": n, "year": n * 12}[unit]
        best = months if best is None else max(best, months)
    return best


def payment_days(text: str) -> int | None:
    """Largest payment window in days ('within 90 days', 'Net 60')."""
    values = []
    for m in PAYMENT_DAYS_RE.finditer(text):
        n = parse_number(m.group("n") or m.group("m") or m.group("k"))
        if n is not None:
            values.append(n)
    return max(values) if values else None


def _clean_place(raw: str) -> str | None:
    place = re.split(r"\s+(?:without|and the (?:federal|united|parties)|applicable|excluding|except|regardless|"
                     r"as|which|this|all|any|the parties)\b|\.\s", raw, maxsplit=1, flags=re.IGNORECASE)[0]
    place = re.sub(r"(?:,? (?:of|and|the))+$", "", place.strip(" .,;"), flags=re.IGNORECASE).strip(" .,;")
    if not place or place.split()[0].lower() in _NOT_A_PLACE:
        return None
    if place.lower() in _LAW_ALIASES:
        return _LAW_ALIASES[place.lower()]
    return place.title().replace(" Of ", " of ").replace(" And ", " and ") if place.isupper() else place


def find_governing_law(text: str) -> str | None:
    """Country or state whose law applies, or None when the contract doesn't say."""
    text = re.sub(r"\s+", " ", text)
    candidates: list[tuple[int, int, str]] = []
    for pattern in (GOV_LAW_RE, GOV_LAW_FRONT_RE, GOV_LAW_ADJ_RE):
        for match in pattern.finditer(text):
            # "a corporation organized under the laws of Delaware" describes a party.
            before = text[max(0, match.start() - 60): match.start() + 12].lower()
            if re.search(r"organi[sz]ed|incorporated|existing|established|formed|registered", before):
                continue
            place = _clean_place(match.group("law"))
            if not place:
                continue
            # Contracts mention many laws (export, tax, privacy). Prefer the sentence that
            # says which law governs or construes *this agreement*.
            around = text[max(0, match.start() - 160): match.end()].lower()
            score = 2 * bool(re.search(r"govern|constru|interpret", match.group(0).lower()))
            score += bool(re.search(r"this (?:\w+ ){0,3}(?:agreement|contract|amendment)|disputes?\b", around))
            score -= 2 * place.lower().startswith(("united states", "u.s", "united nations"))
            candidates.append((-score, match.start(), place))
    return min(candidates)[2] if candidates else None


def extract_entities(text: str, payment_text: str | None = None,
                     governing_text: str | None = None) -> ContractEntities:
    entities = ContractEntities()
    head = text[:1500]

    party = PARTY_RE.search(head)
    if party:
        entities.parties = [p.strip(" ,\"") for p in (party.group("a"), party.group("b"))]

    date = DATE_RE.search(head)
    if date:
        entities.effective_date = date.group(1)

    seen: list[str] = []
    for amount in AMOUNT_RE.findall(text):
        amount = amount.strip().rstrip(",.")
        if amount not in seen:
            seen.append(amount)
    entities.amounts = seen[:10]

    entities.payment_days = payment_days(payment_text if payment_text is not None else text)

    entities.governing_law = find_governing_law(governing_text or text)

    durations: list[str] = []
    for m in DURATION_RE.finditer(text):
        value = re.sub(r"\s+", " ", m.group(0))
        if value.lower() not in (d.lower() for d in durations):
            durations.append(value)
    entities.durations = durations[:12]
    return entities

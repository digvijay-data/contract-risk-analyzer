"""Clause-type classification using a weighted legal lexicon.

Each clause type has heading keywords (strong signal) and body phrases (weaker signal).
The scorer is transparent on purpose: every label can be traced back to the phrases
that produced it, which matters when a non-lawyer needs to trust the output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Clause


@dataclass(frozen=True)
class ClauseType:
    key: str
    label: str
    heading_terms: tuple[str, ...]
    body_terms: tuple[str, ...]


CLAUSE_TYPES: tuple[ClauseType, ...] = (
    ClauseType(
        "scope", "Scope of Work",
        ("scope", "services", "statement of work", "deliverables", "purpose"),
        ("shall design", "shall develop", "shall deliver", "will deliver", "shall advise",
         "statement of work", "schedule a", "annexure", "revisions", "revise", "deliverables",
         "will build"),
    ),
    ClauseType(
        "payment", "Payment & Fees",
        ("payment", "fees", "fee", "compensation", "invoic", "subscription"),
        ("shall pay", "invoice", "payable", "payment", "paid", "fee", "inr", "usd", "rs.",
         "late payment", "interest", "deposit", "gst", "net ", "milestone"),
    ),
    ClauseType(
        "term_renewal", "Term & Renewal",
        ("term", "renewal", "duration"),
        ("automatically renew", "auto-renew", "renew", "initial term", "remains in force",
         "commences on", "continues for", "non-renewal"),
    ),
    ClauseType(
        "termination", "Termination",
        ("termination", "terminate", "suspension"),
        ("may terminate", "terminate this agreement", "upon termination", "on termination",
         "written notice", "for convenience", "suspend", "cancel"),
    ),
    ClauseType(
        "liability", "Limitation of Liability",
        ("liability", "limitation of liability"),
        ("liable", "liability", "consequential damages", "indirect", "aggregate liability",
         "loss of profits", "shall not exceed", "limited to"),
    ),
    ClauseType(
        "indemnification", "Indemnification",
        ("indemn", "hold harmless"),
        ("indemnify", "hold harmless", "defend", "third-party claims", "any and all claims"),
    ),
    ClauseType(
        "ip", "Intellectual Property",
        ("intellectual property", "ownership", "work product", "licen", "no licence"),
        ("intellectual property", "assigns", "right, title and interest", "work product",
         "moral rights", "pre-existing", "licence", "license", "owned by", "copyright",
         "property", "ownership", "source files", "inventions"),
    ),
    ClauseType(
        "confidentiality", "Confidentiality",
        ("confidential", "non-disclosure", "obligations", "return of information"),
        ("confidential", "disclose", "non-public", "receiving party", "return or destroy",
         "portfolio", "case study", "in confidence"),
    ),
    ClauseType(
        "non_compete", "Non-Compete & Exclusivity",
        ("non-compete", "non compete", "exclusivity", "restrictive covenant"),
        ("competitor", "competing", "shall not provide services", "exclusively",
         "not accept other", "non-compete"),
    ),
    ClauseType(
        "non_solicit", "Non-Solicitation",
        ("non-solicit", "non solicit"),
        ("solicit", "hire any employee"),
    ),
    ClauseType(
        "amendment", "Amendment",
        ("amendment", "changes to terms", "modification"),
        ("modify", "amend", "updated terms", "modified terms"),
    ),
    ClauseType(
        "assignment", "Assignment",
        ("assignment",),
        ("assign this agreement", "subcontract", "without consent"),
    ),
    ClauseType(
        "governing_law", "Governing Law & Disputes",
        ("governing law", "jurisdiction", "dispute", "arbitration"),
        ("governed by", "laws of", "courts", "arbitration", "jurisdiction", "class action",
         "jury"),
    ),
    ClauseType(
        "warranty", "Warranties",
        ("warrant", "representation"),
        ("warrants", "as is", "disclaims", "merchantability", "fitness for a particular"),
    ),
    ClauseType(
        "data_protection", "Data Protection",
        ("data protection", "privacy", "data"),
        ("personal data", "customer data", "privacy policy", "subprocessor", "gdpr", "dpdp"),
    ),
    ClauseType(
        "penalties", "Penalties & Delays",
        ("late delivery", "delay", "penalt", "liquidated damages", "service credits"),
        ("penalty", "liquidated damages", "for each day of delay", "deduct", "service credits",
         "deadline", "delayed"),
    ),
    ClauseType(
        "relationship", "Relationship of Parties",
        ("independent contractor", "relationship"),
        ("independent contractor", "not an employee", "free to work"),
    ),
)

CLAUSE_LABELS = {ct.key: ct.label for ct in CLAUSE_TYPES} | {
    "preamble": "Preamble / Parties",
    "other": "Other",
}

HEADING_WEIGHT = 3.0
BODY_WEIGHT = 1.0


def _count(term: str, text: str) -> int:
    # Word-boundary at the start only, so 'indemn' matches 'indemnify' and 'indemnity'.
    return len(re.findall(r"(?<![a-z])" + re.escape(term), text))


def score_types(heading: str | None, body: str) -> dict[str, float]:
    """Return a raw score per clause type for the given heading and body."""
    heading_l = (heading or "").lower()
    body_l = body.lower()
    scores: dict[str, float] = {}
    for ct in CLAUSE_TYPES:
        score = 0.0
        if heading_l:
            score += HEADING_WEIGHT * sum(1 for t in ct.heading_terms if _count(t, heading_l))
        score += BODY_WEIGHT * sum(min(_count(t, body_l), 2) for t in ct.body_terms)
        if score:
            scores[ct.key] = score
    return scores


def classify_clause(clause: Clause) -> tuple[str, float]:
    """Predict the clause type and a 0-1 confidence (share of the total score)."""
    if clause.heading and clause.heading.lower() == "preamble":
        return "preamble", 1.0
    scores = score_types(clause.heading, clause.text)
    if not scores:
        return "other", 0.0
    best = max(scores, key=scores.get)
    total = sum(scores.values())
    return best, round(scores[best] / total, 2)


def classify_all(clauses: list[Clause]) -> list[Clause]:
    for clause in clauses:
        clause.clause_type, clause.type_confidence = classify_clause(clause)
    return clauses

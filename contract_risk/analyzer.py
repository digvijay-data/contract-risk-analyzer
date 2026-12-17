"""High-level API: analyze a contract in one call."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from .classifier import CLAUSE_LABELS, classify_all
from .extractors import extract_entities
from .llm import LLMReview, fallback_review, llm_review
from .models import Clause, ContractEntities, Finding, RiskScore
from .parser import load_text, normalize, split_clauses
from .rules import contract_rules, detect_contract_kind, evaluate_clause
from .scorer import score_findings


@dataclass
class AnalysisReport:
    title: str
    contract_kind: str
    clauses: list[Clause]
    findings: list[Finding]
    entities: ContractEntities
    score: RiskScore
    review: LLMReview | None = None
    text: str = field(default="", repr=False)

    def findings_for(self, clause_index: int) -> list[Finding]:
        return [f for f in self.findings if f.clause_index == clause_index]

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "contract_kind": self.contract_kind,
            "score": asdict(self.score),
            "entities": asdict(self.entities),
            "clauses": [
                {
                    "index": c.index,
                    "label": c.label,
                    "type": c.clause_type,
                    "type_label": CLAUSE_LABELS.get(c.clause_type, c.clause_type),
                    "type_confidence": c.type_confidence,
                    "risk_points": sum(f.severity.weight for f in self.findings_for(c.index)),
                    "text": c.text,
                }
                for c in self.clauses
            ],
            "findings": [f.to_dict() for f in self.findings],
            "review": self.review.to_dict() if self.review else None,
        }


def _title(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("["):
            return line[:120]
    return "Untitled contract"


def analyze_text(text: str, *, use_llm: bool = False, home_jurisdiction: str | None = "India",
                 model: str | None = None) -> AnalysisReport:
    """Analyze contract text.

    Args:
        text: Raw contract text.
        use_llm: Ask Claude for an executive summary and redlines (falls back to a
            rule-based summary when no API key is configured).
        home_jurisdiction: The reader's jurisdiction; a different governing law is
            flagged. Pass ``None`` to disable the check.
        model: Override the Claude model id.
    """
    text = normalize(text)
    clauses = classify_all(split_clauses(text))

    findings: list[Finding] = []
    for clause in clauses:
        findings.extend(evaluate_clause(clause))

    payment_text = " ".join(c.text for c in clauses if c.clause_type == "payment") or None
    entities = extract_entities(text, payment_text=payment_text)
    findings.extend(contract_rules(text, clauses, home_jurisdiction, entities.governing_law))
    findings.sort(key=lambda f: (-f.severity.rank, f.clause_index if f.clause_index is not None else 999))

    report = AnalysisReport(
        title=_title(text),
        contract_kind=detect_contract_kind(text),
        clauses=clauses,
        findings=findings,
        entities=entities,
        score=score_findings(findings),
        text=text,
    )
    if use_llm:
        report.review = llm_review(report, text, model=model) if model else llm_review(report, text)
    else:
        report.review = fallback_review(report)
    return report


def analyze_file(path: str | Path, **kwargs) -> AnalysisReport:
    return analyze_text(load_text(path), **kwargs)

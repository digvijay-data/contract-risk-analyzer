"""Core data structures shared across the analyzer."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Severity(str, Enum):
    """Severity of a single finding, ordered from least to most serious."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def weight(self) -> int:
        """Points this severity adds to the contract risk score."""
        return SEVERITY_WEIGHTS[self]

    @property
    def rank(self) -> int:
        return list(Severity).index(self)


SEVERITY_WEIGHTS: dict[Severity, int] = {
    Severity.INFO: 0,
    Severity.LOW: 3,
    Severity.MEDIUM: 7,
    Severity.HIGH: 14,
    Severity.CRITICAL: 24,
}


@dataclass
class Clause:
    """One section of a contract, as produced by the segmenter."""

    index: int
    number: str | None
    heading: str | None
    text: str
    start: int
    end: int
    clause_type: str = "other"
    type_confidence: float = 0.0

    @property
    def label(self) -> str:
        """Human readable reference such as 'Section 4 - Intellectual Property'."""
        parts = []
        if self.number:
            parts.append(f"Section {self.number}")
        if self.heading:
            parts.append(self.heading.title() if self.heading.isupper() else self.heading)
        return " - ".join(parts) if parts else f"Clause {self.index + 1}"


@dataclass
class Finding:
    """A risk detected by a rule, tied to a clause (or to the whole contract)."""

    rule_id: str
    title: str
    category: str
    severity: Severity
    explanation: str
    recommendation: str
    suggested_redline: str | None = None
    clause_index: int | None = None
    clause_label: str | None = None
    evidence: str | None = None

    def to_dict(self) -> dict:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass
class KeyTerm:
    """A contract term located by the trained clause model."""

    key: str
    label: str
    group: str
    question: str
    clause_index: int
    clause_label: str
    passage: str
    confidence: float


@dataclass
class ContractEntities:
    """Key facts pulled out of the contract text."""

    parties: list[str] = field(default_factory=list)
    effective_date: str | None = None
    amounts: list[str] = field(default_factory=list)
    payment_days: int | None = None
    governing_law: str | None = None
    durations: list[str] = field(default_factory=list)


@dataclass
class RiskScore:
    score: int
    level: str
    by_category: dict[str, int]
    severity_counts: dict[str, int]

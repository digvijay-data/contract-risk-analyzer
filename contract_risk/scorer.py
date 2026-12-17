"""Turn findings into a 0-100 contract risk score."""

from __future__ import annotations

import math
from collections import Counter

from .models import Finding, RiskScore, Severity
from .rules import CATEGORIES

# Saturation constant: ~60 points of findings gives a score of ~63. The curve keeps a
# single critical issue visible (24 pts -> 33) without letting long contracts with many
# small issues hit 100.
SATURATION = 60.0

LEVELS = ((75, "Critical"), (50, "High"), (25, "Moderate"), (0, "Low"))


def risk_level(score: int) -> str:
    for threshold, name in LEVELS:
        if score >= threshold:
            return name
    return "Low"


def score_findings(findings: list[Finding]) -> RiskScore:
    total = sum(f.severity.weight for f in findings)
    score = round(100 * (1 - math.exp(-total / SATURATION)))

    by_category = {key: 0 for key in CATEGORIES}
    for f in findings:
        by_category[f.category] = by_category.get(f.category, 0) + f.severity.weight

    counts = Counter(f.severity.value for f in findings)
    severity_counts = {s.value: counts.get(s.value, 0) for s in reversed(Severity)}
    return RiskScore(score, risk_level(score), by_category, severity_counts)

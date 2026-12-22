"""Render an AnalysisReport as Markdown (for download, email or a GitHub issue)."""

from __future__ import annotations

from .models import Severity
from .rules import CATEGORIES, KIND_LABELS

ICONS = {
    Severity.CRITICAL: "🔴", Severity.HIGH: "🟠", Severity.MEDIUM: "🟡",
    Severity.LOW: "🔵", Severity.INFO: "⚪",
}


def to_markdown(report) -> str:
    s, e = report.score, report.entities
    lines = [
        f"# Contract Risk Report: {report.title}",
        "",
        f"**Risk score:** {s.score}/100 ({s.level})  ",
        f"**Contract type:** {KIND_LABELS.get(report.contract_kind, report.contract_kind)}  ",
        f"**Parties:** {', '.join(e.parties) or 'not detected'}  ",
        f"**Effective date:** {e.effective_date or 'not detected'}  ",
        f"**Governing law:** {e.governing_law or 'not detected'}  ",
        f"**Amounts:** {', '.join(e.amounts) or 'none found'}",
        "",
        "> Automated review for information only. It is not legal advice; have a lawyer "
        "review important contracts.",
        "",
    ]
    if report.review:
        lines += ["## Summary", "", report.review.executive_summary, ""]
        if report.review.source != "rules":
            lines += [f"_AI review by {report.review.source}_", ""]

    counts = ", ".join(f"{n} {sev}" for sev, n in s.severity_counts.items() if n)
    lines += ["## Findings", "", f"{len(report.findings)} issue(s): {counts or 'none'}.", ""]
    for f in report.findings:
        lines += [
            f"### {ICONS[f.severity]} {f.title} ({f.severity.value})",
            f"*{f.clause_label} · {CATEGORIES.get(f.category, f.category)}*",
            "",
        ]
        if f.evidence:
            lines += [f"> {f.evidence}", ""]
        lines += [f"**Why it matters:** {f.explanation}", "",
                  f"**What to ask for:** {f.recommendation}", ""]
        if f.suggested_redline:
            lines += [f"**Suggested wording:** _{f.suggested_redline}_", ""]

    if report.key_terms:
        lines += ["## Key terms located", "",
                  "Found by a model trained on 408 real contracts. Being listed doesn't make a term bad.", "",
                  "| Term | Where | Check |", "|---|---|---|"]
        seen = set()
        for t in sorted(report.key_terms, key=lambda t: -t.confidence):
            if t.key not in seen:
                seen.add(t.key)
                lines.append(f"| {t.label} | {t.clause_label.replace('|', '/')} | {t.question} |")
        lines.append("")

    if report.review and report.review.additional_risks:
        lines += ["## Additional risks spotted by the AI review", ""]
        for r in report.review.additional_risks:
            lines.append(f"- **{r['issue']}** ({r['severity']}, {r['clause']}): \"{r['evidence']}\"")
        lines.append("")

    if report.review and report.review.negotiation_points:
        lines += ["## Negotiation checklist", ""]
        for i, p in enumerate(report.review.negotiation_points, 1):
            lines.append(f"{i}. **{p['point']}**: {p['suggested_wording']}")
        lines.append("")

    lines += ["## Risk by category", "", "| Category | Points |", "|---|---:|"]
    for key, points in sorted(s.by_category.items(), key=lambda kv: -kv[1]):
        if points:
            lines.append(f"| {CATEGORIES.get(key, key)} | {points} |")
    return "\n".join(lines).rstrip() + "\n"

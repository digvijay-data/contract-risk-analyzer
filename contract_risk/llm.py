"""Optional LLM review layer using Claude.

The rule engine always runs. When the ``anthropic`` package is installed and credentials
are available, Claude reads the contract together with the rule findings and adds an
executive summary, extra risks the rules missed, and negotiation-ready redlines.
Without credentials every function here degrades to a deterministic, rule-based summary,
so the app, CLI and tests work offline.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

DEFAULT_MODEL = os.getenv("CONTRACT_RISK_MODEL", "claude-opus-5-5")

SYSTEM_PROMPT = """You are a contract review assistant for freelancers, consultants and small \
businesses (often in India). You review the contract from the point of view of the party \
receiving it. You are not a lawyer and you never present your output as legal advice.

You receive the contract text and a list of findings from a rule engine. Your job:
1. Write a plain-English executive summary (3-5 sentences) of what the contract asks of \
the reader and where the biggest risks are.
2. List additional risks the rule engine missed, each tied to a specific clause. Do not \
repeat the rule findings. Return an empty list if there are none.
3. Give the 3-6 most valuable negotiation points, in priority order, each with a concrete \
replacement wording the reader can send to the other side.
Quote clause text exactly when you cite evidence. Be specific and brief."""

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "executive_summary": {"type": "string"},
        "additional_risks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "clause": {"type": "string"},
                    "issue": {"type": "string"},
                    "severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
                    "evidence": {"type": "string"},
                },
                "required": ["clause", "issue", "severity", "evidence"],
                "additionalProperties": False,
            },
        },
        "negotiation_points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "point": {"type": "string"},
                    "suggested_wording": {"type": "string"},
                },
                "required": ["point", "suggested_wording"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["executive_summary", "additional_risks", "negotiation_points"],
    "additionalProperties": False,
}


@dataclass
class LLMReview:
    executive_summary: str
    additional_risks: list[dict] = field(default_factory=list)
    negotiation_points: list[dict] = field(default_factory=list)
    source: str = "rules"  # "rules" (offline fallback) or the model id
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "executive_summary": self.executive_summary,
            "additional_risks": self.additional_risks,
            "negotiation_points": self.negotiation_points,
            "source": self.source,
            "error": self.error,
        }


def llm_available() -> bool:
    """True when the SDK is installed and an API key is configured."""
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def fallback_review(report) -> LLMReview:
    """Deterministic summary built from rule findings (used when no LLM is available)."""
    from .rules import KIND_LABELS

    s = report.score
    worst = sorted(report.findings, key=lambda f: f.severity.rank, reverse=True)
    parties = " and ".join(report.entities.parties) or "the parties"
    kind = KIND_LABELS.get(report.contract_kind, report.contract_kind)
    summary = (
        f"This {kind} contract between {parties} has a {s.level.lower()} "
        f"risk score of {s.score}/100 with {len(report.findings)} issue(s) flagged."
    )
    if worst:
        top = "; ".join(f.title for f in worst[:3])
        summary += f" The most serious issues are: {top}."
    else:
        summary += " No significant one-sided terms were detected."
    points = [
        {"point": f"{f.title} ({f.clause_label})", "suggested_wording": f.suggested_redline}
        for f in worst
        if f.suggested_redline
    ][:6]
    return LLMReview(summary, [], points, source="rules")


def _findings_payload(report) -> str:
    return json.dumps(
        [
            {"clause": f.clause_label, "issue": f.title, "severity": f.severity.value,
             "evidence": f.evidence}
            for f in report.findings
        ],
        indent=1,
    )


def llm_review(report, text: str, model: str = DEFAULT_MODEL) -> LLMReview:
    """Ask Claude for a deeper review; fall back to the rule summary on any failure."""
    if not llm_available():
        return fallback_review(report)

    import anthropic

    client = anthropic.Anthropic()
    user_content = (
        f"<contract>\n{text}\n</contract>\n\n"
        f"<rule_findings>\n{_findings_payload(report)}\n</rule_findings>\n\n"
        f"Rule-engine risk score: {report.score.score}/100 ({report.score.level})."
    )
    try:
        response = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
            output_config={
                "effort": "medium",
                "format": {"type": "json_schema", "schema": REVIEW_SCHEMA},
            },
            # On a policy refusal, the API re-runs the request on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIConnectionError as exc:
        return _with_error(report, f"Could not reach the Claude API: {exc}")
    except anthropic.AuthenticationError:
        return _with_error(report, "Claude API key was rejected.")
    except anthropic.RateLimitError:
        return _with_error(report, "Claude API rate limit reached; try again shortly.")
    except anthropic.APIStatusError as exc:
        return _with_error(report, f"Claude API error {exc.status_code}: {exc.message}")

    if response.stop_reason == "refusal":
        return _with_error(report, "The model declined to review this document.")
    text_out = "".join(b.text for b in response.content if b.type == "text")
    try:
        data = json.loads(text_out)
    except json.JSONDecodeError:
        return _with_error(report, "The model returned an unreadable response.")
    return LLMReview(
        executive_summary=data.get("executive_summary", ""),
        additional_risks=data.get("additional_risks", []),
        negotiation_points=data.get("negotiation_points", []),
        source=response.model,
    )


def _with_error(report, message: str) -> LLMReview:
    review = fallback_review(report)
    review.error = message
    return review

import json

import pytest

from contract_risk import analyze_file, analyze_text
from contract_risk.cli import main
from contract_risk.report import to_markdown
from contract_risk.scorer import risk_level


@pytest.mark.parametrize("name,level", [
    ("freelance_web_dev_risky.txt", "Critical"),
    ("saas_subscription.txt", "Critical"),
    ("consulting_agreement_india.txt", "High"),
    ("freelance_design_balanced.txt", "Low"),
    ("mutual_nda.txt", "Low"),
])
def test_sample_risk_levels(samples_dir, name, level):
    assert analyze_file(samples_dir / name).score.level == level


def test_risky_contract_is_ranked_above_balanced(samples_dir):
    risky = analyze_file(samples_dir / "freelance_web_dev_risky.txt").score.score
    fair = analyze_file(samples_dir / "freelance_design_balanced.txt").score.score
    assert risky > 90 and fair < 10


def test_findings_sorted_by_severity(samples_dir):
    findings = analyze_file(samples_dir / "freelance_web_dev_risky.txt").findings
    ranks = [f.severity.rank for f in findings]
    assert ranks == sorted(ranks, reverse=True)


def test_report_serialises(samples_dir):
    report = analyze_file(samples_dir / "saas_subscription.txt")
    data = json.loads(json.dumps(report.to_dict()))
    assert data["score"]["level"] == "Critical"
    assert {c["type"] for c in data["clauses"]} >= {"payment", "liability", "termination"}
    md = to_markdown(report)
    assert "# Contract Risk Report" in md and "Suggested wording" in md


def test_llm_falls_back_without_key(samples_dir):
    report = analyze_file(samples_dir / "consulting_agreement_india.txt", use_llm=True)
    assert report.review.source == "rules"
    assert "64/100" in report.review.executive_summary or "/100" in report.review.executive_summary
    assert report.review.negotiation_points


def test_empty_text_does_not_crash():
    report = analyze_text("")
    assert report.score.score >= 0


@pytest.mark.parametrize("score,level", [(0, "Low"), (25, "Moderate"), (50, "High"), (75, "Critical")])
def test_risk_level_thresholds(score, level):
    assert risk_level(score) == level


def test_cli_json_and_fail_above(samples_dir, capsys):
    path = str(samples_dir / "freelance_web_dev_risky.txt")
    assert main(["analyze", path, "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["score"]["level"] == "Critical"
    assert main(["analyze", path, "--fail-above", "50"]) == 2

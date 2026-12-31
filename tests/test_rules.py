import pytest

from contract_risk.classifier import classify_clause
from contract_risk.models import Clause, Severity
from contract_risk.rules import RULES, contract_rules, evaluate_clause


def run(text: str, heading: str | None = None) -> dict[str, Severity]:
    clause = Clause(0, "1", heading, text, 0, len(text))
    clause.clause_type, _ = classify_clause(clause)
    return {f.rule_id: f.severity for f in evaluate_clause(clause)}


def test_rule_ids_are_unique():
    ids = [r.id for r in RULES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("text,heading,rule,severity", [
    ("Client shall pay within 90 days of acceptance.", "PAYMENT", "PAY_LONG_WINDOW", Severity.HIGH),
    ("Invoices are payable within 60 days.", "PAYMENT", "PAY_LONG_WINDOW", Severity.MEDIUM),
    ("Contractor's liability shall be unlimited.", "LIABILITY", "LIABILITY_UNLIMITED", Severity.CRITICAL),
    ("Contractor shall indemnify Client against any and all claims regardless of the cause.",
     "INDEMNITY", "INDEMNITY_BROAD", Severity.CRITICAL),
    ("For three (3) years after termination Contractor shall not work for any competitor.",
     "NON-COMPETE", "NON_COMPETE", Severity.CRITICAL),
    ("During the term only, Contractor shall not provide services to any competitor for six (6) months.",
     "NON-COMPETE", "NON_COMPETE", Severity.MEDIUM),
    ("This Agreement shall automatically renew unless notice is given at least ninety (90) days before.",
     "TERM", "AUTO_RENEWAL", Severity.MEDIUM),
    ("This Agreement shall automatically renew unless either party gives thirty (30) days' notice.",
     "TERM", "AUTO_RENEWAL", Severity.LOW),
    ("Company may terminate on 7 days' notice. Contractor may terminate on 90 days' notice.",
     "TERMINATION", "NOTICE_ASYMMETRY", Severity.MEDIUM),
    ("All work product shall be the property of Client immediately upon creation.",
     "INTELLECTUAL PROPERTY", "IP_BEFORE_PAYMENT", Severity.HIGH),
])
def test_rule_fires_with_expected_severity(text, heading, rule, severity):
    assert run(text, heading).get(rule) == severity


@pytest.mark.parametrize("text,heading,rule", [
    ("Invoices are payable within 15 days.", "PAYMENT", "PAY_LONG_WINDOW"),
    ("Neither party shall be liable for consequential damages. Each party's aggregate liability "
     "shall not exceed the fees paid.", "LIABILITY", "LIABILITY_UNLIMITED"),
    ("Each party shall indemnify the other against any and all third-party claims to the extent "
     "caused by its negligence.", "INDEMNITY", "INDEMNITY_BROAD"),
    ("Upon receipt of full payment, Designer assigns all rights to Client immediately.",
     "INTELLECTUAL PROPERTY", "IP_BEFORE_PAYMENT"),
    ("Either party may terminate at any time for convenience on 14 days' notice.",
     "TERMINATION", "TERMINATION_AT_WILL_ONE_SIDED"),
    ("Either party may terminate on 30 days' notice.", "TERMINATION", "NOTICE_ASYMMETRY"),
    ("This Agreement may be amended only in writing signed by both parties.",
     "AMENDMENT", "UNILATERAL_AMENDMENT"),
])
def test_mitigated_or_fair_clauses_do_not_fire(text, heading, rule):
    assert rule not in run(text, heading)


def test_evidence_is_the_matching_sentence():
    text = "Work starts in May. Contractor's liability shall be unlimited. Thanks."
    clause = Clause(0, "1", "LIABILITY", text, 0, len(text))
    finding = next(f for f in evaluate_clause(clause) if f.rule_id == "LIABILITY_UNLIMITED")
    assert finding.evidence == "Contractor's liability shall be unlimited."


def test_missing_protections_for_services_contract():
    text = "SERVICES AGREEMENT\n1. FEES\nClient shall pay a fee of INR 10,000."
    clause = Clause(0, "1", "FEES", "Client shall pay a fee of INR 10,000.", 0, 10, "payment")
    ids = {f.rule_id for f in contract_rules(text, [clause], "India", None)}
    assert {"MISSING_LIABILITY_CAP", "MISSING_TERMINATION", "MISSING_GOVERNING_LAW",
            "MISSING_DISPUTE_RESOLUTION", "MISSING_LATE_FEE"} <= ids


def test_foreign_law_flag_is_configurable():
    text = "AGREEMENT\nThis Agreement is governed by the laws of Singapore."
    assert any(f.rule_id == "FOREIGN_GOVERNING_LAW"
               for f in contract_rules(text, [], "India", "Singapore"))
    assert not any(f.rule_id == "FOREIGN_GOVERNING_LAW"
                   for f in contract_rules(text, [], None, "Singapore"))


@pytest.mark.parametrize(("rule", "sentence"), [
    # Real wording from commercial contracts that used to raise a false alarm.
    ("IP_BEFORE_PAYMENT", "Either party may terminate immediately if the other makes an assignment for creditors "
                          "or a receiver takes its property."),
    ("PAY_SUBJECTIVE_ACCEPTANCE", "Company may approve or reject uses of its trademarks in its sole discretion."),
    ("CONFIDENTIALITY_PERPETUAL", "Licensor grants a perpetual license to confidential manufacturing know-how."),
    ("LIABILITY_LOW_CAP", "Liability shall not exceed the fees paid in the preceding 12 months."),
    ("LIABILITY_UNLIMITED", "Person means any corporation, trust or unlimited liability company."),
    ("INDEMNITY_BROAD", "Agent shall indemnify Company from any and all losses arising from Agent's breach."),
    ("ASSIGNMENT_ONE_SIDED", "Either party may assign this Agreement without consent to an affiliate."),
    ("PENALTY_DELAY", "The parties may end this Agreement without payment of any penalty if approval is late."),
])
def test_fair_real_wording_is_not_flagged(rule, sentence):
    clause = Clause(0, "1", None, sentence, 0, len(sentence))
    assert rule not in {f.rule_id for f in evaluate_clause(clause)}


def test_wider_indemnity_is_still_flagged_when_breach_is_also_mentioned():
    text = "Vendor shall indemnify Client from any and all losses arising from breach or any act or omission of Vendor."
    assert "INDEMNITY_BROAD" in {f.rule_id for f in evaluate_clause(Clause(0, "1", None, text, 0, len(text)))}

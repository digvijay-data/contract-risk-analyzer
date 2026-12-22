import numpy as np
import pytest

from contract_risk import analyze_file, analyze_text
from contract_risk.clause_model import TERMS, get_model, split_passages

UNSEEN = {  # wording the regex rules miss, typical of negotiated commercial contracts
    "non_compete": "During the Term and for two (2) years thereafter, Distributor shall refrain from engaging, "
                   "directly or indirectly, in any business that competes with the Products in the Territory.",
    "governing_law": "This Agreement shall be construed and interpreted in accordance with the laws of the State "
                     "of New York, without regard to its conflict of laws principles.",
    "audit_rights": "Licensor may, upon ten (10) days notice, have an independent accountant inspect the books and "
                    "records of Licensee to verify the royalties due.",
    "anti_assignment": "Neither party may assign this Agreement without the prior written consent of the other.",
}


@pytest.mark.parametrize("key", UNSEEN)
def test_detects_term(key):
    model = get_model()
    probs = model.predict_proba(UNSEEN[key])
    i = model.keys.index(key)
    assert probs[i] >= model.thresholds[i]


def test_boilerplate_triggers_nothing():
    model = get_model()
    probs = model.predict_proba("The headings in this document are for convenience only.")
    assert not np.any(probs >= model.thresholds)


def test_every_term_has_weights():
    assert get_model().keys == [t.key for t in TERMS]


def test_passages_cover_the_text_in_order():
    text = "First sentence here is long enough to stand alone as a passage of text. " * 30 + "x" * 1500
    spans = split_passages(text)
    assert spans[0][0] == 0 and spans[-1][1] == len(text)
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:], strict=False))


def test_empty_text_is_safe():
    assert analyze_text("").key_terms == []


def test_real_contract_finds_terms_the_rules_miss(samples_dir):
    report = analyze_file(samples_dir / "real_cnet_promotion_1998.txt")
    rule_ids = {f.rule_id for f in report.findings}
    assert {"MODEL_NON_COMPETE", "MODEL_EXCLUSIVITY"} <= rule_ids
    assert report.entities.governing_law == "California"
    assert report.to_dict()["key_terms"]


def test_model_does_not_repeat_a_rule_finding(samples_dir):
    ids = {f.rule_id for f in analyze_file(samples_dir / "freelance_web_dev_risky.txt").findings}
    assert "NON_COMPETE" in ids and "MODEL_NON_COMPETE" not in ids

"""Score the full analyzer on the 102 real CUAD test contracts.

    python scripts/evaluate_real.py --cuad ../cuad/data.zip

Compares regex rules alone with rules plus the trained model, checks whether the located passage is
the right one, and measures governing-law extraction. Writes reports/real_contract_eval.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contract_risk import analyze_text  # noqa: E402
from contract_risk.cuad import load_contracts  # noqa: E402

RULE_FOR_TERM = {
    "non_compete": {"NON_COMPETE"},
    "exclusivity": {"EXCLUSIVITY"},
    "no_solicit_employees": {"NON_SOLICIT"},
    "liquidated_damages": {"PENALTY_DELAY"},
    "renewal_term": {"AUTO_RENEWAL"},
}
ALIASES = {"England": "english", "China": "prc", "Germany": "german"}


def prf(pred: set, gold: set) -> dict:
    tp = len(pred & gold)
    p, r = tp / max(len(pred), 1), tp / max(len(gold), 1)
    return {"found": tp, "of": len(gold), "false_alarms": len(pred - gold), "precision": round(p, 3),
            "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def overlaps(passage: str, golds: list[str]) -> bool:
    passage = " ".join(passage.split())
    for gold in golds:
        gold = " ".join(gold.split())
        if gold[:80] in passage or passage[:80] in gold or gold[-80:] in passage or passage[-80:] in gold:
            return True
    return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cuad", required=True)
    args = ap.parse_args()
    contracts = load_contracts(args.cuad, "test")
    started = time.perf_counter()
    reports = [analyze_text(c.text) for c in contracts]
    seconds = (time.perf_counter() - started) / len(contracts)

    by_term = {}
    for term, rules in RULE_FOR_TERM.items():
        gold = {i for i, c in enumerate(contracts) if term in c.spans}
        by_term[term] = {
            "rules": prf({i for i, r in enumerate(reports) if any(f.rule_id in rules for f in r.findings)}, gold),
            "model": prf({i for i, r in enumerate(reports) if any(t.key == term for t in r.key_terms)}, gold),
        }

    right = total = 0
    for c, r in zip(contracts, reports, strict=True):
        for key, spans in c.spans.items():
            hits = [t for t in r.key_terms if t.key == key]
            if hits:
                total += 1
                best = max(hits, key=lambda t: t.confidence)
                right += overlaps(best.passage, [c.text[a:b] for a, b in spans])

    law = {"contracts_with_law": 0, "correct": 0, "wrong": 0, "missed": 0, "invented": 0}
    for c, r in zip(contracts, reports, strict=True):
        got = r.entities.governing_law
        gold = " ".join(" ".join(c.text[a:b] for a, b in c.spans.get("governing_law", [])).lower().split())
        if not gold:
            law["invented"] += bool(got)
            continue
        law["contracts_with_law"] += 1
        if not got:
            law["missed"] += 1
        elif got.lower() in gold or ALIASES.get(got, "\0") in gold:
            law["correct"] += 1
        else:
            law["wrong"] += 1

    result = {"contracts": len(contracts), "seconds_per_contract": round(seconds, 2), "by_term": by_term,
              "best_passage_correct": {"right": right, "of": total, "share": round(right / total, 3)},
              "governing_law": law}
    (ROOT / "reports/real_contract_eval.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

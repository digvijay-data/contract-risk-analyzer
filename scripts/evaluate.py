"""Evaluate clause classification and risk detection against hand-labelled data.

Two datasets:
  * data/labels/sample_contracts.json  - the five sample contracts, labelled clause by clause
                                          (used while developing the rules).
  * data/labels/clause_benchmark.jsonl - 40 standalone clauses with no headings and different
                                          wording, written and labelled before the rules were
                                          run on them (a held-out check).

Usage:  python scripts/evaluate.py [--markdown]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contract_risk import analyze_file  # noqa: E402
from contract_risk.classifier import classify_clause  # noqa: E402
from contract_risk.models import Clause  # noqa: E402
from contract_risk.rules import evaluate_clause  # noqa: E402


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def evaluate_samples() -> dict:
    labels = json.loads((ROOT / "data/labels/sample_contracts.json").read_text())
    correct = total = tp = fp = fn = level_ok = 0
    errors = []
    for name, gold in labels.items():
        report = analyze_file(ROOT / "data/samples" / name)
        for clause in report.clauses:
            if clause.number in gold["clause_types"]:
                total += 1
                if clause.clause_type == gold["clause_types"][clause.number]:
                    correct += 1
                else:
                    errors.append(f"{name} s{clause.number}: {clause.clause_type} != "
                                  f"{gold['clause_types'][clause.number]}")
        predicted = {f.rule_id for f in report.findings}
        expected = set(gold["risks"])
        tp += len(predicted & expected)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
        errors += [f"{name}: false positive {r}" for r in predicted - expected]
        errors += [f"{name}: missed {r}" for r in expected - predicted]
        level_ok += report.score.level == gold["expected_level"]
    p, r, f = prf(tp, fp, fn)
    return {"name": "Sample contracts (dev)", "clauses": total, "type_accuracy": correct / total,
            "precision": p, "recall": r, "f1": f, "risk_labels": tp + fn,
            "level_accuracy": level_ok / len(labels), "errors": errors}


def evaluate_benchmark() -> dict:
    rows = [json.loads(line) for line in
            (ROOT / "data/labels/clause_benchmark.jsonl").read_text().splitlines() if line.strip()]
    correct = tp = fp = fn = 0
    errors = []
    for i, row in enumerate(rows):
        clause = Clause(index=0, number=None, heading=None, text=row["text"], start=0,
                        end=len(row["text"]))
        clause.clause_type, clause.type_confidence = classify_clause(clause)
        if clause.clause_type == row["type"]:
            correct += 1
        else:
            errors.append(f"#{i} type {clause.clause_type} != {row['type']}")
        predicted = {f.rule_id for f in evaluate_clause(clause)}
        expected = set(row["risks"])
        tp += len(predicted & expected)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
        errors += [f"#{i} false positive {r}" for r in predicted - expected]
        errors += [f"#{i} missed {r}" for r in expected - predicted]
    p, r, f = prf(tp, fp, fn)
    return {"name": "Clause benchmark (held-out)", "clauses": len(rows),
            "type_accuracy": correct / len(rows), "precision": p, "recall": r, "f1": f,
            "risk_labels": tp + fn, "level_accuracy": None, "errors": errors}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--markdown", action="store_true", help="print a README-ready table")
    args = parser.parse_args()
    results = [evaluate_samples(), evaluate_benchmark()]

    if args.markdown:
        print("| Dataset | Clauses | Clause-type accuracy | Risk precision | Risk recall | Risk F1 |")
        print("|---|---:|---:|---:|---:|---:|")
        for r in results:
            print(f"| {r['name']} | {r['clauses']} | {r['type_accuracy']:.0%} | "
                  f"{r['precision']:.0%} | {r['recall']:.0%} | {r['f1']:.2f} |")
        return

    for r in results:
        print(f"\n{r['name']}")
        print(f"  clauses:              {r['clauses']}")
        print(f"  clause-type accuracy: {r['type_accuracy']:.1%}")
        print(f"  risk precision:       {r['precision']:.1%}")
        print(f"  risk recall:          {r['recall']:.1%}")
        print(f"  risk F1:              {r['f1']:.3f}")
        if r["level_accuracy"] is not None:
            print(f"  risk-level accuracy:  {r['level_accuracy']:.0%}")
        for e in r["errors"]:
            print(f"    - {e}")


if __name__ == "__main__":
    main()

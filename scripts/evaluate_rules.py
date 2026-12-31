"""How many risk flags on real contracts are genuine?

    python scripts/evaluate_rules.py

Reads data/labels/real_rule_findings.jsonl: every sentence the clause rules flagged in the 102 CUAD
test contracts, plus 102 other CUAD contracts that were never looked at while editing the rules.
A flag is genuine when the quoted sentence really contains the risk named by the rule.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    rows = [json.loads(line) for line in
            (ROOT / "data/labels/real_rule_findings.jsonl").read_text(encoding="utf-8").splitlines()]
    result = {}
    for split, version in (("cuad_test", "v2"), ("cuad_test", "v3"), ("cuad_train_fresh", "v3")):
        flags = [r for r in rows if r["split"] == split and version in r["flagged_by"]]
        by_rule = defaultdict(lambda: [0, 0])
        for r in flags:
            by_rule[r["rule"]][0] += r["genuine"]
            by_rule[r["rule"]][1] += 1
        genuine = sum(r["genuine"] for r in flags)
        result[f"{split}/{version}"] = {
            "flags": len(flags), "genuine": genuine, "precision": round(genuine / len(flags), 3),
            "by_rule": {k: {"genuine": g, "flags": n} for k, (g, n) in sorted(by_rule.items())}}
        print(f"{split:18} {version}  {genuine:3} of {len(flags):3} flags genuine  ({genuine / len(flags):.0%})")
    (ROOT / "reports/rule_precision.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()

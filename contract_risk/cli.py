"""Command line interface: ``contract-risk analyze path/to/contract.pdf``."""

from __future__ import annotations

import argparse
import json
import sys

from .analyzer import analyze_file
from .llm import llm_available
from .report import to_markdown

COLORS = {"critical": "\033[91m", "high": "\033[93m", "medium": "\033[33m", "low": "\033[94m",
          "info": "\033[90m"}
RESET = "\033[0m"


def _print_summary(report, color: bool) -> None:
    def c(sev: str, text: str) -> str:
        return f"{COLORS[sev]}{text}{RESET}" if color else text

    s = report.score
    print(f"\n{report.title}")
    print(f"Risk score: {s.score}/100 ({s.level})   type: {report.contract_kind}")
    print(f"Parties: {', '.join(report.entities.parties) or '-'}")
    print(f"Governing law: {report.entities.governing_law or '-'}\n")
    for f in report.findings:
        print(f"  {c(f.severity.value, f'[{f.severity.value.upper():8}]')} {f.title}  "
              f"({f.clause_label})")
    if report.review:
        print(f"\nSummary: {report.review.executive_summary}")
        if report.review.error:
            print(f"(AI review unavailable: {report.review.error})")
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="contract-risk",
                                     description="Flag risky clauses in a contract.")
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("analyze", help="analyze a .txt, .md, .pdf or .docx contract")
    a.add_argument("path")
    a.add_argument("--format", choices=["summary", "markdown", "json"], default="summary")
    a.add_argument("--llm", action="store_true",
                   help="add a Claude review (needs ANTHROPIC_API_KEY; falls back to rules)")
    a.add_argument("--jurisdiction", default="India",
                   help="your home jurisdiction; other governing laws are flagged ('' to disable)")
    a.add_argument("--fail-above", type=int, metavar="SCORE",
                   help="exit with code 2 if the risk score is above SCORE (for CI/batch use)")
    args = parser.parse_args(argv)

    if args.llm and not llm_available():
        print("Note: ANTHROPIC_API_KEY not set; using the rule-based summary.", file=sys.stderr)
    report = analyze_file(args.path, use_llm=args.llm, home_jurisdiction=args.jurisdiction or None)

    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    elif args.format == "markdown":
        print(to_markdown(report))
    else:
        _print_summary(report, color=sys.stdout.isatty())

    if args.fail_above is not None and report.score.score > args.fail_above:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

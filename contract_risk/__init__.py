"""Contract & Agreement Risk Analyzer.

>>> from contract_risk import analyze_text
>>> report = analyze_text(open("contract.txt").read())
>>> report.score.score, report.score.level
"""

from .analyzer import AnalysisReport, analyze_file, analyze_text
from .models import Clause, Finding, Severity

__all__ = ["AnalysisReport", "Clause", "Finding", "Severity", "analyze_file", "analyze_text"]
__version__ = "1.0.0"

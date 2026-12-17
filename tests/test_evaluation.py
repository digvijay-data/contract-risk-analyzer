"""Guard against regressions on the labelled datasets."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "evaluate", Path(__file__).resolve().parents[1] / "scripts" / "evaluate.py")
evaluate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluate)


def test_sample_contracts_metrics():
    r = evaluate.evaluate_samples()
    assert r["type_accuracy"] >= 0.95 and r["f1"] >= 0.95 and r["level_accuracy"] == 1


def test_clause_benchmark_metrics():
    r = evaluate.evaluate_benchmark()
    assert r["type_accuracy"] >= 0.9 and r["precision"] >= 0.95 and r["recall"] >= 0.9

"""Train the clause model on CUAD and score it on the untouched official test split.

    git clone --depth 1 https://github.com/TheAtticusProject/cuad ../cuad
    pip install -r requirements-train.txt
    python scripts/train_clause_model.py --cuad ../cuad/data.zip

Regularisation and per-term thresholds come from 5-fold cross-validation grouped by contract on
the 408 training contracts. The 102 test contracts are only used for the final numbers in
``reports/cuad_metrics.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from joblib import Parallel, delayed
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contract_risk.clause_model import MODEL_PATH, TERMS, tokenize  # noqa: E402
from contract_risk.cuad import Passages, load_contracts, to_passages  # noqa: E402

KEYS = [t.key for t in TERMS]
C_GRID = (3.0, 30.0)
FOLDS = 5


def label_matrix(passages: Passages) -> np.ndarray:
    return np.array([[k in labels for k in KEYS] for labels in passages.labels], dtype=np.int8)


def features(passages: Passages) -> list[list[str]]:
    return [tokenize(t, h) for t, h in zip(passages.texts, passages.headings, strict=True)]


def new_vectorizer(max_features: int) -> TfidfVectorizer:
    return TfidfVectorizer(analyzer=lambda grams: grams, min_df=3, max_features=max_features,
                           sublinear_tf=True, dtype=np.float32)


def fit_one(X, y, C: float) -> tuple[np.ndarray, float]:
    clf = LogisticRegression(alpha=1 / C, class_weight={0: 1, 1: 4}, tol=1e-6, max_iter=300).fit(X, y)
    return clf.coef_[0], float(clf.intercept_[0])


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def by_contract(values: np.ndarray, groups: np.ndarray, n: int) -> np.ndarray:
    """Max over each contract's passages."""
    out = np.zeros((n, values.shape[1]), dtype=float)
    np.maximum.at(out, groups, values)
    return out


def prf(pred: np.ndarray, gold: np.ndarray) -> tuple[float, float, float]:
    tp = int((pred & gold).sum())
    p = tp / max(int(pred.sum()), 1)
    r = tp / max(int(gold.sum()), 1)
    return p, r, 2 * p * r / (p + r) if p + r else 0.0


def pick_threshold(scores: np.ndarray, gold: np.ndarray) -> float:
    """Threshold with the best contract-level F1, averaged over its neighbours for stability."""
    grid = np.arange(0.10, 0.91, 0.02)
    f1 = np.array([prf(scores >= t, gold)[2] for t in grid])
    smooth = np.convolve(np.pad(f1, 2, mode="edge"), np.ones(5) / 5, mode="valid")
    return float(grid[int(smooth.argmax())])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cuad", required=True, help="path to CUAD's data.zip")
    ap.add_argument("--max-features", type=int, default=40000)
    args = ap.parse_args()

    train_contracts = load_contracts(args.cuad, "train")
    train = to_passages(train_contracts)
    Y, groups = label_matrix(train), np.array(train.contract)
    grams = features(train)
    print(f"train: {len(train_contracts)} contracts, {len(grams):,} passages")

    # Out-of-fold probabilities for every C.
    folds = []
    for tr, va in GroupKFold(FOLDS).split(grams, groups=groups):
        vec = new_vectorizer(args.max_features)
        X_tr = vec.fit_transform([grams[i] for i in tr])
        X_tr.sort_indices()  # joblib hands workers a read-only copy, so sort before sharing
        folds.append((tr, va, X_tr, vec.transform([grams[i] for i in va])))
    jobs = [(f, k, c) for f in range(FOLDS) for k in range(len(KEYS)) for c in range(len(C_GRID))]
    fits = Parallel(n_jobs=-1)(delayed(fit_one)(folds[f][2], Y[folds[f][0], k], C_GRID[c]) for f, k, c in jobs)
    oof = np.zeros((len(C_GRID), len(grams), len(KEYS)), dtype=np.float32)
    for (f, k, c), (w, b) in zip(jobs, fits, strict=True):
        oof[c, folds[f][1], k] = sigmoid(folds[f][3] @ w + b)

    gold_c = by_contract(Y, groups, len(train_contracts)) > 0
    ap_by_c = [np.mean([average_precision_score(Y[:, k], oof[c, :, k]) for k in range(len(KEYS))])
               for c in range(len(C_GRID))]
    best_c = int(np.argmax(ap_by_c))
    scores = by_contract(oof[best_c], groups, len(train_contracts))
    thresholds = np.array([pick_threshold(scores[:, k], gold_c[:, k]) for k in range(len(KEYS))])
    print("CV mean AP by C:", dict(zip(C_GRID, np.round(ap_by_c, 3), strict=True)))

    vec = new_vectorizer(args.max_features)
    X = vec.fit_transform(grams)
    X.sort_indices()
    final = Parallel(n_jobs=-1)(delayed(fit_one)(X, Y[:, k], C_GRID[best_c]) for k in range(len(KEYS)))
    coef = np.array([w for w, _ in final], dtype=np.float16)
    intercept = np.array([b for _, b in final], dtype=np.float32)
    meta = {"keys": KEYS, "vocab": vec.get_feature_names_out().tolist()}
    np.savez_compressed(MODEL_PATH, meta=np.array(json.dumps(meta)), idf=vec.idf_.astype(np.float16),
                        coef=coef, intercept=intercept, thresholds=thresholds.astype(np.float32))
    print(f"saved {MODEL_PATH.name}: {MODEL_PATH.stat().st_size / 1e6:.1f} MB")

    # Final numbers on the official test split.
    test_contracts = load_contracts(args.cuad, "test")
    test = to_passages(test_contracts)
    Yt, gt = label_matrix(test), np.array(test.contract)
    P = sigmoid(vec.transform(features(test)) @ coef.astype(np.float32).T + intercept)
    pred = by_contract(P, gt, len(test_contracts)) >= thresholds
    gold = by_contract(Yt, gt, len(test_contracts)) > 0
    terms = {}
    for k, key in enumerate(KEYS):
        p, r, f = prf(pred[:, k], gold[:, k])
        terms[key] = {"contracts_with_term": int(gold[:, k].sum()), "precision": round(p, 3), "recall": round(r, 3),
                      "f1": round(f, 3), "passage_ap": round(float(average_precision_score(Yt[:, k], P[:, k])), 3)}
        print(f"  {key:24} n={terms[key]['contracts_with_term']:3} P={p:.2f} R={r:.2f} F1={f:.2f} "
              f"AP={terms[key]['passage_ap']:.2f}")
    p, r, f = prf(pred, gold)
    report = {
        "dataset": "CUAD v1, official split",
        "train_contracts": len(train_contracts), "test_contracts": len(test_contracts),
        "train_passages": len(grams), "test_passages": len(test.texts), "C": C_GRID[best_c],
        "micro": {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3)},
        "macro_f1": round(float(np.mean([t["f1"] for t in terms.values()])), 3),
        "mean_passage_ap": round(float(np.mean([t["passage_ap"] for t in terms.values()])), 3),
        "terms": terms,
    }
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/cuad_metrics.json").write_text(json.dumps(report, indent=2) + "\n")
    print({k: v for k, v in report.items() if k != "terms"})


if __name__ == "__main__":
    main()

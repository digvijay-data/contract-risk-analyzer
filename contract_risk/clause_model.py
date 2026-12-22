"""Trained detector for contract terms, learned from 510 real commercial contracts (CUAD).

The regex rules in ``rules.py`` are precise but only see wording someone thought of. This
module complements them with a statistical model: one logistic regression per term over
word 1-2 grams, trained by ``scripts/train_clause_model.py`` on contracts annotated by
lawyers (CUAD v1, CC BY 4.0).

Inference needs only NumPy. The weights live in a small ``.npz`` file instead of a pickle, so
they load on any Python or scikit-learn version and can't execute code.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from .models import Clause, KeyTerm

MODEL_PATH = Path(__file__).with_name("clause_model.npz")
MAX_PASSAGE_CHARS = 700


@dataclass(frozen=True)
class Term:
    key: str
    cuad_name: str
    label: str
    group: str
    question: str  # what the reader should check when the term is present


TERMS: tuple[Term, ...] = (
    Term("cap_on_liability", "Cap On Liability", "Liability cap or exclusion", "Liability",
         "Is there a real cap, is it mutual, and is it at least 12 months of fees?"),
    Term("uncapped_liability", "Uncapped Liability", "Liability without a limit", "Liability",
         "Which claims have no limit, and do they apply to both sides?"),
    Term("liquidated_damages", "Liquidated Damages", "Liquidated damages", "Liability",
         "How much is payable, what triggers it, and is there a maximum?"),
    Term("insurance", "Insurance", "Insurance requirement", "Liability",
         "Do you already hold this cover? If not, price it in or ask to drop it."),
    Term("warranty_duration", "Warranty Duration", "Warranty period", "Liability",
         "How long must you fix defects for free?"),
    Term("covenant_not_to_sue", "Covenant Not To Sue", "Promise not to sue or challenge", "Liability",
         "Which rights or claims are you giving up?"),
    Term("non_compete", "Non-Compete", "Non-compete", "Restrictions",
         "Who is restricted, for how long, and in which market?"),
    Term("exclusivity", "Exclusivity", "Exclusivity", "Restrictions",
         "Are you barred from other clients or suppliers, and what do you get in return?"),
    Term("no_solicit_customers", "No-Solicit Of Customers", "No soliciting customers", "Restrictions",
         "Does it cover customers you already had before this contract?"),
    Term("no_solicit_employees", "No-Solicit Of Employees", "No soliciting staff", "Restrictions",
         "Is it mutual and limited in time?"),
    Term("rofr", "Rofr/Rofo/Rofn", "Right of first refusal or offer", "Restrictions",
         "Does someone else get first pick before you can deal with others?"),
    Term("change_of_control", "Change Of Control", "Change of control", "Restrictions",
         "What happens if your business is sold or restructured?"),
    Term("anti_assignment", "Anti-Assignment", "Limits on assignment", "Restrictions",
         "Do you need consent to transfer or subcontract, and does the other side?"),
    Term("ip_assignment", "Ip Ownership Assignment", "IP ownership transfer", "IP & licences",
         "What transfers, when, and is it conditional on payment?"),
    Term("joint_ip", "Joint Ip Ownership", "Joint IP ownership", "IP & licences",
         "Can each owner use and license the work without the other's consent?"),
    Term("license_grant", "License Grant", "Licence grant", "IP & licences",
         "What use is licensed, to whom, and for how long?"),
    Term("perpetual_license", "Irrevocable Or Perpetual License", "Perpetual or irrevocable licence",
         "IP & licences", "Does the licence survive non-payment or termination?"),
    Term("revenue_sharing", "Revenue/Profit Sharing", "Revenue or profit share", "Money",
         "How is the share calculated, and can you check the numbers?"),
    Term("minimum_commitment", "Minimum Commitment", "Minimum purchase or volume", "Money",
         "What do you owe if you don't reach the minimum?"),
    Term("volume_restriction", "Volume Restriction", "Usage or volume limit", "Money",
         "What does it cost to go over the limit?"),
    Term("audit_rights", "Audit Rights", "Audit rights", "Money",
         "How often, at whose cost, and with how much notice?"),
    Term("termination_convenience", "Termination For Convenience", "Termination without cause", "Term & exit",
         "Can you leave on the same notice, and is finished work paid for?"),
    Term("renewal_term", "Renewal Term", "Renewal", "Term & exit",
         "Does it renew by itself? Put the opt-out date in your calendar."),
    Term("renewal_notice", "Notice Period To Terminate Renewal", "Notice to stop renewal", "Term & exit",
         "How many days before the end must you give notice?"),
    Term("post_termination", "Post-Termination Services", "Duties after termination", "Term & exit",
         "What must you still deliver after the end, and is it paid?"),
    Term("governing_law", "Governing Law", "Governing law", "Term & exit",
         "Is it a place where you can afford to bring or defend a claim?"),
)
TERM_BY_KEY = {t.key: t for t in TERMS}

_TOKEN = re.compile(r"\d[\d,.]*|[a-z][a-z'\-]*[a-z]|[a-z]")
_SENTENCE_END = re.compile(r"(?<=[.;:])\s+(?=[A-Z(\"\d])|\n\s*\n")


def tokenize(text: str, heading: str | None = None) -> list[str]:
    """Word 1-2 grams with numbers masked. Heading words become separate features."""
    words = ["<num>" if w[0].isdigit() else w for w in _TOKEN.findall(text.lower())]
    grams = words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]
    if heading:
        grams += [f"h:{w}" for w in _TOKEN.findall(heading.lower()) if not w[0].isdigit()]
    return grams


def split_passages(text: str, max_chars: int = MAX_PASSAGE_CHARS) -> list[tuple[int, int]]:
    """Cut a clause into sentence-aligned passages; returns (start, end) offsets."""
    cuts = [0] + [m.end() for m in _SENTENCE_END.finditer(text)] + [len(text)]
    spans: list[tuple[int, int]] = []
    for start, end in zip(cuts, cuts[1:], strict=False):
        while end - start > max_chars:  # run-on sentence: cut at a space
            cut = text.rfind(" ", start + max_chars // 2, start + max_chars)
            cut = cut if cut > 0 else start + max_chars
            spans.append((start, cut))
            start = cut
        if not text[start:end].strip():
            continue
        # Very short fragments ("7.2", "Notices.") carry no meaning alone: join them on.
        if spans and spans[-1][1] == start and (spans[-1][1] - spans[-1][0] < 80 or end - start < 40):
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((start, end))
    return spans


class ClauseModel:
    def __init__(self, path: Path = MODEL_PATH):
        with np.load(path, allow_pickle=False) as data:
            meta = json.loads(str(data["meta"]))
            self.keys: list[str] = meta["keys"]
            self.vocab = {g: i for i, g in enumerate(meta["vocab"])}
            self.idf = data["idf"].astype(np.float32)
            self.coef = data["coef"].astype(np.float32)  # terms x vocab
            self.intercept = data["intercept"].astype(np.float32)
            self.thresholds = data["thresholds"].astype(np.float32)

    def _vector(self, text: str, heading: str | None) -> tuple[np.ndarray, np.ndarray]:
        counts = Counter(g for g in tokenize(text, heading) if g in self.vocab)
        if not counts:
            return np.empty(0, dtype=int), np.empty(0, dtype=np.float32)
        idx = np.fromiter((self.vocab[g] for g in counts), dtype=int)
        values = np.fromiter((1 + math.log(c) for c in counts.values()), dtype=np.float32) * self.idf[idx]
        return idx, values / np.linalg.norm(values)

    def predict_proba(self, text: str, heading: str | None = None) -> np.ndarray:
        idx, values = self._vector(text, heading)
        z = self.coef[:, idx] @ values + self.intercept
        return 1 / (1 + np.exp(-z))

    def detect(self, clauses: list[Clause]) -> list[KeyTerm]:
        """Best-scoring passage per term and clause, where it clears that term's threshold."""
        found: list[KeyTerm] = []
        for clause in clauses:
            best: dict[int, tuple[float, str]] = {}
            for start, end in split_passages(clause.text):
                passage = clause.text[start:end].strip()
                probs = self.predict_proba(passage, clause.heading)
                for i in np.flatnonzero(probs >= self.thresholds):
                    if i not in best or probs[i] > best[i][0]:
                        best[int(i)] = (float(probs[i]), passage)
            for i, (prob, passage) in best.items():
                term = TERM_BY_KEY[self.keys[i]]
                found.append(KeyTerm(term.key, term.label, term.group, term.question, clause.index,
                                     clause.label, passage, round(prob, 3)))
        return found


@lru_cache(maxsize=1)
def get_model() -> ClauseModel:
    return ClauseModel()


def detect_terms(clauses: list[Clause]) -> list[KeyTerm]:
    return get_model().detect(clauses)

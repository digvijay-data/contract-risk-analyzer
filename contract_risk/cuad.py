"""Read CUAD v1 (https://github.com/TheAtticusProject/cuad) into labelled passages.

Only needed for training and evaluation, never at runtime.
"""

from __future__ import annotations

import json
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .clause_model import TERMS, split_passages
from .parser import normalize, split_clauses

FILES = {"train": "train_separate_questions.json", "test": "test.json"}
_KEY_BY_NAME = {t.cuad_name: t.key for t in TERMS}


@dataclass
class Contract:
    title: str
    text: str
    spans: dict[str, list[tuple[int, int]]]  # term key -> character spans in ``text``


@dataclass
class Passages:
    texts: list[str] = field(default_factory=list)
    headings: list[str | None] = field(default_factory=list)
    labels: list[set[str]] = field(default_factory=list)
    contract: list[int] = field(default_factory=list)


def load_contracts(zip_path: str | Path, split: str) -> list[Contract]:
    """Load the official CUAD split, with annotations moved onto our normalised text."""
    with zipfile.ZipFile(zip_path) as archive:
        documents = json.loads(archive.read(FILES[split]))["data"]
    contracts = []
    for doc in documents:
        paragraph = doc["paragraphs"][0]
        raw = paragraph["context"]
        spans = defaultdict(set)
        for qa in paragraph["qas"]:
            # Training ids end in "__Cap On Liability_0", test ids in "__Cap On Liability".
            key = _KEY_BY_NAME.get(re.sub(r"_\d+$", "", qa["id"].split("__")[-1]))
            if not key:
                continue
            for answer in qa["answers"]:
                start = len(normalize(raw[: answer["answer_start"]] + "|")) - 1
                length = len(normalize(answer["text"]))
                spans[key].add((start, start + length))
        contracts.append(Contract(doc["title"], normalize(raw), {k: sorted(v) for k, v in spans.items()}))
    return contracts


def to_passages(contracts: list[Contract]) -> Passages:
    """Segment contracts exactly as the analyzer does and label each passage by span overlap."""
    out = Passages()
    for c_index, contract in enumerate(contracts):
        cursor = 0
        for clause in split_clauses(contract.text):
            offset = contract.text.find(clause.text, max(cursor, clause.start))
            if offset < 0:
                offset = clause.start
            for start, end in split_passages(clause.text):
                a, b = offset + start, offset + end
                labels = set()
                for key, spans in contract.spans.items():
                    for s, e in spans:
                        overlap = min(b, e) - max(a, s)
                        # Most of the annotation, or a solid chunk of this passage, must be covered.
                        if overlap > 0 and (overlap >= 0.5 * (e - s) or overlap >= 0.5 * (b - a)):
                            labels.add(key)
                            break
                out.texts.append(clause.text[start:end].strip())
                out.headings.append(clause.heading)
                out.labels.append(labels)
                out.contract.append(c_index)
            cursor = offset
    return out

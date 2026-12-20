"""A small MeCab connection table learned from corrected segmentation examples."""

import csv
import re
from pathlib import Path

MODEL = Path(__file__).resolve().parent / "corpus/corrections/model.tsv"
HEADER = ["previous", "next", "cost"]


def save(path, pairs):
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(HEADER)
        for (a, b), value in sorted(pairs.items()):
            writer.writerow(["|".join(a), "|".join(b), value])


def read(path=MODEL):
    pairs, groups = {}, {}
    with path.open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f, delimiter="\t")
        if next(rows, None) != HEADER:
            raise ValueError("Expected MeCab word-pair costs")
        for previous, following, raw in rows:
            key = tuple(tuple(field.split("|")) for field in (previous, following))
            for group in key:
                if tuple(sorted(set(group))) != group:
                    raise ValueError("Repeated or unordered spellings")
                for word in group:
                    if not re.fullmatch(r"[\u3400-\u9fff]+", word) or groups.setdefault(word, group) != group:
                        raise ValueError(f"Invalid or conflicting spelling group for {word}")
            value = int(raw)
            if key in pairs or not value or not -32768 <= value <= 32767:
                raise ValueError(f"Duplicate or invalid pair: {key}")
            pairs[key] = value
    return pairs


def contexts(pairs):
    """Use one ID per lexical group in both directions. ID 0 stays neutral."""
    groups = sorted({group for pair in pairs for group in pair})
    if len(groups) >= 65535:
        raise ValueError("Too many lexical contexts for MeCab")
    ids = {w: i for i, group in enumerate(groups, 1) for w in group}
    size = len(groups) + 1
    # MeCab 0.996 initializes unlisted cells to 0. Previous right ID comes first.
    lines = [f"{size} {size}", "0 0 0"]
    for (a, b), value in sorted(pairs.items()):
        lines.append(f"{ids[a[0]]} {ids[b[0]]} {value}")
    return ids, "\n".join(lines) + "\n"

"""A small MeCab connection table learned from corrected segmentation examples."""

import csv
import re
from pathlib import Path

MODEL = Path(__file__).resolve().parent / "corpus/corrections/model.tsv"
HEADER = ["previous", "next", "cost"]
BOS, EOS = ("<BOS>",), ("<EOS>",)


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
            if key == (BOS, EOS):
                raise ValueError("A learned boundary needs a lexical endpoint")
            for side, group in enumerate(key):
                if group == (BOS if side == 0 else EOS):
                    continue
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


def contexts(pairs, *, reserve_zero=False):
    """Only a dictionary with nonzero default and unknown IDs can target BOS/EOS."""
    groups = {group for pair in pairs for group in pair}
    if groups & {BOS, EOS} and not reserve_zero:
        raise ValueError("Sentence boundary costs require an exclusive BOS/EOS ID")
    first = 2 if reserve_zero else 1
    groups = sorted(groups - {BOS, EOS})
    size = len(groups) + first
    if size > 65535:
        raise ValueError("Too many lexical contexts for MeCab")
    ids = {w: i for i, group in enumerate(groups, first) for w in group}
    # MeCab 0.996 initializes unlisted cells to 0. Previous right ID comes first.
    lines = [f"{size} {size}", "0 0 0"]
    for (a, b), value in sorted(pairs.items()):
        lines.append(f"{0 if a == BOS else ids[a[0]]} {0 if b == EOS else ids[b[0]]} {value}")
    return ids, "\n".join(lines) + "\n"

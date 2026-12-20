"""Inspect a local CC-CEDICT snapshot and optional UD training file offline."""

import argparse
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

from .annotation import HERE, OPAQUE, REFERENCE, entry_id, parse_entry
from .by_part import normalize, request


def audit(source, conllu=None):
    spellings = Counter()
    ids = set()
    rows = Counter()
    sizes = Counter()
    with source.open(encoding="utf-8") as stream:
        for line in stream:
            if line.startswith("#") or not line.strip():
                continue
            entry = parse_entry(line)
            identifier = entry_id(entry)
            if identifier in ids:
                raise ValueError(f"Duplicate entry ID: {identifier}")
            ids.add(identifier)
            spellings.update({entry["traditional"], entry["simplified"]})
            parts = list(entry["parts"].values())
            rows["entries"] += 1
            rows["parts"] += len(parts)
            rows["CL:"] += any("CL:" in p for p in parts)
            rows["(bound form)"] += any("(bound form)" in p for p in parts)
            rows["used in + single target"] += any(OPAQUE.fullmatch(p) for p in parts)
            rows["references only"] += all(REFERENCE.fullmatch(p) for p in parts)
            plan = request(entry)
            if plan is None:
                normalize(entry)
                sizes[0] += 1
            else:
                sizes[len(plan[0]["parts"])] += 1
    print(dict(rows))
    print("distinct spellings", len(spellings))
    print("model parts per entry", dict(sorted(sizes.items())))
    print("model requests", len(ids) - sizes[0], "rule-only", sizes[0])
    if not conllu:
        return

    data = conllu.read_bytes()
    print("UD SHA-256", hashlib.sha256(data).hexdigest())
    tags = defaultdict(Counter)
    for line in data.decode().splitlines():
        fields = line.split("\t")
        if fields[0].isdigit():  # integer token IDs only
            tags[fields[1]][fields[3]] += 1

    matched = set(tags).intersection(spellings)
    ambiguous = {w for w in matched if len(tags[w]) > 1}
    for title, words in [
        ("all UD", tags),
        ("exact spelling", matched),
        ("matched with multiple UPOS", ambiguous),
        ("of these with one source entry", {w for w in ambiguous if spellings[w] == 1}),
    ]:
        print(title, len(words), "types,", sum(sum(tags[w].values()) for w in words), "tokens")
    for word in "研究 學習 在 了 是 的 第一 之後 被 觀".split():
        print(word, dict(tags[word]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("conllu", nargs="?", type=Path)
    args = parser.parse_args()
    audit(HERE.parent / "cedict_ts.u8", args.conllu)

"""Keep an audit trail for dictionary-incompatible teacher labels and OOV spans."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

from pos.annotation import as_entry
from pos.by_part import fixed, options
from pos.source import Source
from .prepare import write_rows
from .teacher import read_rows, report, write_corpus


def compatible(token, row):
    """Reject only when every part explicitly rules out this analysis."""
    parts = as_entry(row)["parts"]
    for gloss in parts.values():
        rule = fixed(gloss)
        if rule == "reference" or rule == (token["tag"], token["form"]):
            return True
        if rule is None:
            tags, forms = options(gloss, len(parts) > 1)
            if token["tag"] in tags and token["form"] in forms:
                return True
    return False


def screen(rows, source):
    """Keep original labels. Report conflicts without writing in a new guess."""
    for row in rows:
        if row["split"] == "diagnostic":
            yield row
            continue
        if row["split"] != "train":
            raise ValueError("Unexpected partition")
        issues = set(row["issues"])
        tokens = []
        for token in row["tokens"]:
            if "entry" in token and not compatible(token, source.rows[token["entry"]]):
                token = {**token, "issue": "gloss_conflict"}
                issues.add(token["issue"])
            tokens.append(token)
        yield {**row, "tokens": tokens, "issues": sorted(issues)}


def review_queue(rows):
    spans = defaultdict(list)
    for row in rows:
        if row["split"] != "train":
            continue
        for token in row["tokens"]:
            if "issue" in token:
                spans[token["issue"], token["w"]].append({"id": row["id"], "offset": token["start"]})
    for (issue, w), contexts in sorted(spans.items(), key=lambda x: -len(x[1])):
        yield {"issue": issue, "w": w, "contexts": contexts}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("annotations", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    source = Source.bundled()
    rows = list(screen(read_rows(args.annotations), source))
    args.out.mkdir(parents=True, exist_ok=False)
    write_rows(args.out / "annotations.jsonl", rows)
    write_rows(args.out / "review.jsonl", review_queue(rows))
    write_corpus(args.out / "train.txt", (r for r in rows if not r["issues"] and r["split"] == "train"))
    stats = report(rows)
    (args.out / "report.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, indent=2))

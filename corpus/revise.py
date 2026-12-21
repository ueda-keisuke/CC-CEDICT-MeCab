"""Apply reviewed, occurrence-specific corrections to a copy of the screened teachers."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from pos.annotation import features
from pos.source import Source
from .evidence import complete_sentences
from .prepare import sha256, write_rows
from .teacher import read_rows

PATCH = Path(__file__).parent / "corrections" / "labels.tsv"


def label(token):
    form = token["form"]
    tag = token["tag"] + ("/" + form if form != "WORD" else "")
    return "|".join((token["traditional"], token["simplified"], token["pinyin"], tag))


def load(path):
    """The same edit can be shared by several explicitly listed occurrences."""
    changes = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        if next(rows, []) != ["locations", "before", "after"]:
            raise ValueError("Expected locations, before and after")
        for locations, before, after in rows:
            if not locations or not before or not after or before == after:
                raise ValueError("Empty or redundant correction")
            for loc in locations.split():
                key, offset = loc.rsplit("@", 1)
                start = int(offset)
                if start < 0 or not key or start in changes[key]:
                    raise ValueError(f"Invalid or repeated token location {loc}")
                changes[key][start] = (before.split(" + "), after)
    if not changes:
        raise ValueError("No corrections")
    return changes


def revise(sentences, changes, source):
    """Never rewrite the text or generalize an edit to a different context."""
    result, counts = [], Counter()
    used = set()
    for row in sentences:
        key, tokens = row["id"], row["tokens"]
        edits = changes.get(key, {})
        if not edits:
            result.append(row)
            continue
        if key in used or row["split"] != "train" or row["issues"]:
            raise ValueError(f"Expected one screened training sentence for {key}")
        used.add(key)
        new, applied = [], set()
        i = 0
        while i < len(tokens):
            t = tokens[i]
            start = t["start"]
            if start not in edits:
                new.append(t)
                i += 1
                continue
            old, target = edits[start]
            span = tokens[i:i + len(old)]
            if [label(x) for x in span] != old or any("entry" not in x for x in span):
                raise ValueError(f"Unexpected original label at {key}@{start}")
            w = "".join(x["w"] for x in span)
            a, b, pin, pos = target.split("|")
            tag, _, form = pos.partition("/")
            form = form or "WORD"
            features(tag, form)
            entry = source.ids.get((a, b, pin))
            if not entry or w not in (a, b) or tag == "PUNCT":
                raise ValueError(f"Invalid replacement for {w} at {key}@{start}")
            token = dict(w=w, start=start, traditional=a, simplified=b, pinyin=pin,
                         entry=entry, tag=tag, form=form)
            if label(token) != target:
                raise ValueError(f"Noncanonical replacement at {key}@{start}")
            if len(span) > 1:
                counts["joined"] += 1
            else:
                counts["reading"] += t["pinyin"] != pin
                counts["pair"] += (t["traditional"], t["simplified"]) != (a, b)
                counts["tag"] += t["tag"] != tag
                counts["form"] += t["form"] != form
            counts["edits"] += 1
            new.append(token)
            i += len(span)
            applied.add(start)
        if applied != edits.keys():
            raise ValueError(f"Missing or overlapping edits for {key}")
        result.append({**row, "tokens": new})
    if unknown := changes.keys() - used:
        raise ValueError(f"Missing reviewed sentence {min(unknown)}")
    counts["changed_sentences"] = len(used)
    return result, counts


def build(annotations, out, patch=PATCH):
    source = Source.bundled()
    rows = list(complete_sentences(read_rows(annotations), source.rows.values()))
    corrected, stats = revise(rows, load(patch), source)
    verified = list(complete_sentences(corrected, source.rows.values()))
    out.mkdir(parents=True, exist_ok=False)
    dest = out / "annotations.jsonl"
    write_rows(dest, verified)
    report = {"input_sha256": sha256(annotations), "patch_sha256": sha256(patch),
              "annotations_sha256": sha256(dest), "sentences": len(verified),
              "tokens_before": sum(len(r["tokens"]) for r in rows),
              "tokens_after": sum(len(r["tokens"]) for r in verified), **stats}
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--patch", type=Path, default=PATCH)
    args = parser.parse_args()
    print(json.dumps(build(args.annotations, args.out, args.patch), indent=2))

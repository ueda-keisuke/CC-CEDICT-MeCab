"""Learn a cost for over-joined two-character words, keeping all CC-CEDICT rows."""

import argparse
import csv
import json
import math
import re
import shutil
import tempfile
from itertools import groupby
from pathlib import Path

from pos.pilot import unique_fields
from short_units import FIXED, HAN
from .correct import DATA, TRAINING, learn, load, spellings, training_examples
from .evidence import complete_sentences
from .prepare import entries, script_tools, sha256, ud
from .teacher import read_rows
from .train import ROOT

REVISIONS = [DATA / "short-train.txt", DATA / "short-contrast.txt", DATA / "lexemes.txt"]
CORRECTIONS = [*TRAINING, *REVISIONS]
COST = 1.0
FACTOR = 0.6


def windows(sentences, groups):
    """Maximal runs of known Han tokens. Never join across a gap, number or symbol."""
    for words in sentences:
        for usable, run in groupby(words, key=lambda w: bool(w in groups and HAN.fullmatch(w))):
            if usable:
                row = list(run)
                if sum(map(len, row)) >= 2:
                    yield row


def training(source, groups, annotations, gsd):
    raw = ud(gsd)
    if not raw or not all(re.fullmatch(r"zhgsd/train[0-9]+", k) for k in raw):
        raise ValueError("Expected the GSD training split")
    # Use the original view once. The 110 protected pairs already come from it.
    _, family = script_tools(source)
    local, _, _ = training_examples([r for f in TRAINING for r in load(f)],
                                    [r for f in REVISIONS for r in load(f)], groups, family)
    teachers = [[t["w"] for t in r["tokens"]]
                for r in complete_sentences(read_rows(annotations), source)]
    if not teachers:
        raise ValueError("Missing sentence teachers")
    known_whole = {w for row in local + teachers for w in row}
    known_whole.update(w for t, s, _, gloss in source if FIXED.search(gloss) for w in (t, s))
    protected = {x for w in known_whole for x in groups.get(w, ())}
    phrases, seen, stats = [], set(), {}
    for name, rows in [("corrections", local), ("qwen", teachers),
                       ("gsd", [[w for w, *_ in s] for s in raw.values()])]:
        unique = []
        for row in rows:
            key = family("".join(row))
            if key not in seen:
                unique.append(row)
                seen.add(key)
        additions = list(windows(unique, groups))
        phrases.extend(additions)
        stats[name] = {"sentences": len(rows), "distinct": len(unique), "windows": len(additions)}
    return phrases, protected, stats


def penalties(learned, labels, protected, factor):
    """Leave single characters, longer compounds and explicitly kept words alone."""
    if not math.isfinite(factor) or not 0 < factor <= 1:
        raise ValueError("Expected a positive factor up to 1")
    result = {}
    with (learned / "words.csv").open(encoding="utf-8", newline="") as f:
        for surface, _, _, cost, label in csv.reader(f):
            forms = labels[label]
            if surface not in forms:
                raise ValueError("The training label changed")
            if (not protected.isdisjoint(forms)
                    or any(len(w) != 2 or not HAN.fullmatch(w) for w in forms)):
                continue
            value = round(factor * int(cost))
            if value > 0:
                for w in forms:
                    if result.setdefault(w, value) != value:
                        raise ValueError("Conflicting spelling costs")
    if not result:
        raise ValueError("No active word costs")
    return result


def build(gsd, annotations, out, *, factor=FACTOR):
    source = entries()
    groups = spellings(source)
    phrases, protected, stats = training(source, groups, annotations, gsd)
    learned, labels = learn(out, phrases, groups, COST, unigram=True)
    costs = penalties(learned, labels, protected, factor)
    report = {"version": 1, "cost": COST, "factor": factor,
              "base_sha256": sha256(ROOT / "cedict.csv"), "source_sha256": sha256(ROOT / "cedict_ts.u8"),
              "gsd_sha256": sha256(gsd), "annotations_sha256": sha256(annotations),
              "corrections": {p.name: sha256(p) for p in CORRECTIONS},
              "train_sha256": sha256(out / "train.txt"), "training": stats, "surfaces": len(costs)}
    with (out / "splits.json").open("x", encoding="utf-8") as f:
        print(json.dumps({**report, "penalties": costs}, ensure_ascii=False, sort_keys=True, indent=2), file=f)
    return report


def apply(model, out, base=ROOT / "cedict.csv"):
    """Change only word costs. POS and lexical context IDs will be fitted separately."""
    data = json.loads(model.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    costs = data["penalties"]
    if (data["version"] != 1 or sha256(base) != data["base_sha256"]
            or sha256(ROOT / "cedict_ts.u8") != data["source_sha256"]):
        raise ValueError("Word costs are for a different source or base dictionary")
    if (not costs or len(costs) != data["surfaces"]
            or any(len(w) != 2 or not HAN.fullmatch(w) or type(c) is not int or not 0 < c <= 32767
                   for w, c in costs.items())):
        raise ValueError("Invalid word costs")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        staged = Path(tmp) / "prior.csv"
        changed, total = rewrite(base, costs, staged)
        with staged.open("rb") as f, out.open("xb") as g:
            shutil.copyfileobj(f, g)
    return {"surfaces": len(costs), "changed_rows": changed, "rows": total,
            "model_sha256": sha256(model), "csv_sha256": sha256(out)}


def rewrite(base, costs, out):
    seen = set()
    total = changed = 0
    with base.open(encoding="utf-8", newline="") as f, out.open("x", encoding="utf-8", newline="") as g:
        writer = csv.writer(g, lineterminator="\n")
        for row in csv.reader(f):
            if len(row) != 12 or row[4:8] != ["*"] * 4:
                raise ValueError("Expected untagged base rows")
            total += 1
            w = row[0]
            value = int(row[3]) + costs.get(w, 0)
            if not -32768 <= value <= 32767:
                raise ValueError(f"Word cost out of range for {w}")
            if w in costs:
                changed += 1
                seen.add(w)
            writer.writerow([w, 0, 0, value, *row[4:]])
    if seen != costs.keys():
        raise ValueError("Unknown surface in cost table")
    return changed, total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    train = commands.add_parser("train")
    train.add_argument("gsd", type=Path, help="zh_gsd-ud-train.conllu")
    train.add_argument("annotations", type=Path)
    train.add_argument("out", type=Path)
    train.add_argument("--factor", type=float, default=FACTOR)
    project = commands.add_parser("apply")
    project.add_argument("model", type=Path)
    project.add_argument("out", type=Path, help="new untagged CSV")
    args = parser.parse_args()
    if args.action == "train":
        report = build(args.gsd, args.annotations, args.out, factor=args.factor)
    else:
        report = apply(args.model, args.out)
    print(json.dumps(report, indent=2))

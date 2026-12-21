"""Learn local segmentation preferences on top of a released POS dictionary."""

import argparse
import json
from pathlib import Path

from pos.annotation import HERE
from pos.segments import analyze, scores
from word_context import read, save
from .assess import unpack
from .correct import DATA, changes, check, disjoint, load, project, spellings, train, weighted
from .prepare import entries, script_tools, sha256
from .train import compile_dictionary


def examples(source, additions, checks):
    groups = spellings(source)
    _, family = script_tools(source)
    seen = set()
    rows = {"added": [w for p in additions for w in load(p)]}
    if not rows["added"]:
        raise ValueError("Provide an annotation file")
    check(rows["added"], groups, seen, family)
    if checks:
        rows["check"] = [w for p in checks for w in load(p)]
        check(rows["check"], groups, seen, family)
    review = [w for p in [HERE / "short.txt", *sorted(DATA.glob("*dev.txt"))] for w in load(p)]
    remaining = disjoint(review, seen, family)
    if remaining:
        rows["development"] = remaining
    return groups, rows, len(review) - len(remaining)


def compare(base, modified, rows):
    results = {}
    for name, gold in rows.items():
        old, new = analyze(base, gold), analyze(modified, gold)
        results[name] = {"before": scores(gold, old), "after": scores(gold, new),
                         "changes": changes(gold, old, new),
                         "misses": [{"expected": " ".join(target), "before": " ".join(x),
                                     "after": " ".join(y)}
                                    for target, x, y in zip(gold, old, new, strict=True) if target != y]}
    return results


def adapt(archive, out, additions, checks=(), *, cost=5.0, factor=1.5):
    """Train only the new examples. Always start from a clean copy of the archive."""
    groups, rows, omitted = examples(entries(), additions, checks)
    out.mkdir(parents=True, exist_ok=False)
    base, modified = out / "before", out / "after"
    base.mkdir()
    manifest = unpack(archive, base)
    compile_dictionary(out, base.name)
    model = weighted(train(out / "training", rows["added"], groups, cost), factor)
    if not model:
        raise ValueError("No nonzero word-pair costs after scaling")
    save(out / "model.tsv", model)
    stats = project(base, modified, read(out / "model.tsv"), compact=True, sparse=True)
    report = {"source_sha256": manifest["source_sha256"], "archive_sha256": sha256(archive),
              "added_sha256": [sha256(p) for p in additions], "checks_sha256": [sha256(p) for p in checks],
              "model_sha256": sha256(out / "model.tsv"), "pairs": len(model),
              "cost": cost, "factor": factor, "projection": stats, "excluded": omitted,
              "metrics": compare(base, modified, rows)}
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--archive", type=Path, default=HERE / "results/qwen4.zip")
    parser.add_argument("--add", type=Path, action="append", required=True, help="one file per occurrence")
    parser.add_argument("--check", type=Path, action="append", default=[], help="examples to keep out of the fit")
    parser.add_argument("--cost", type=float, default=5.0)
    parser.add_argument("--factor", type=float, default=1.5)
    args = parser.parse_args()
    report = adapt(args.archive, args.out, args.add, args.check, cost=args.cost, factor=args.factor)
    print("pairs", report["pairs"], "excluded", report["excluded"])
    for name, result in report["metrics"].items():
        print(name, result["before"]["exact"], "->", result["after"]["exact"],
              "/", result["before"]["sentences"], result["changes"])

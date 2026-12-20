"""Evaluate a frozen MeCab directory against both UD test views. No tuning here."""
import argparse
import json
from pathlib import Path

from pos.annotation import HERE
from pos.segments import analyze, decode, scores, spans
from .parallel import paired_interval
from .prepare import entries, script_tools, sha256, ud
from .teacher import read_rows


def oov(gold, predicted, vocabulary):
    """OOV refers to a non-punctuation surface absent from bundled CC-CEDICT."""
    count = found = 0
    for tokens, hypothesis in zip(gold, predicted, strict=True):
        guessed = spans(hypothesis)
        start = 0
        for word, upos, *_ in tokens:
            end = start + len(word)
            if upos != "PUNCT" and word not in vocabulary:
                count += 1
                found += (start, end) in guessed
            start = end
    return {"count": count, "matched": found, "recall": found / count if count else None}


def heldout(directory, annotations, selected):
    source = entries()
    vocabulary = {w for row in source for w in row[:2]}
    inputs = [directory / f"zh_{name}-ud-test.conllu" for name in ("gsd", "gsdsimp")]
    a, b = map(ud, inputs)
    if a.keys() != b.keys() or not all(k.startswith("zhgsd/test") for k in a):
        raise ValueError("Expected parallel UD test data")
    training = tuple(ud(directory / f"zh_{name}-ud-train.conllu") for name in ("gsd", "gsdsimp"))
    _, family = script_tools(source, training)
    used = {r["family"] for r in read_rows(annotations) if r["split"] == "train"}
    for view in [*training, *(ud(directory / f"zh_{name}-ud-dev.conllu") for name in ("gsd", "gsdsimp"))]:
        used.update(family("".join(t[0] for t in words)) for words in view.values())
    used.update(family(line) for line in (HERE / "short.txt").read_text(encoding="utf-8").splitlines())
    used.update(family(line.split("\t")[0]) for line in
                (HERE / "contrasts.tsv").read_text(encoding="utf-8").splitlines()[1:])
    keep = [k for k in a if all(family("".join(t[0] for t in v[k])) not in used for v in (a, b))]
    if not keep:
        raise ValueError("No independent sentence pairs")
    result = {"sha256": {p.name: sha256(p) for p in inputs},
              "dictionary_sha256": {n: sha256(selected / n) for n in ("cedict.csv", "matrix.def")},
              "pairs": len(a), "excluded_pairs": len(a) - len(keep)}
    for label, view in (("hant", a), ("hans", b)):
        gold = [view[k] for k in keep]
        ref = [[w[0] for w in row] for row in gold]
        legacy, short = decode(ref, False), decode(ref, True)
        trained = analyze(selected, ref)
        stats = {}
        for name, pred in (("legacy", legacy), ("short", short), ("trial", trained)):
            stats[name] = {**scores(ref, pred), "oov": oov(gold, pred, vocabulary)}
        stats["short_minus_legacy_interval"] = paired_interval(ref, legacy, short)
        stats["trial_minus_short_interval"] = paired_interval(ref, short, trained)
        result[label] = stats
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("annotations", type=Path)
    p.add_argument("selected", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    report = heldout(args.directory, args.annotations, args.selected)
    with args.out.open("x", encoding="utf-8") as f:
        print(json.dumps(report, indent=2), file=f)
    print(json.dumps(report, indent=2))

"""Compare frozen training volumes on the independent UD Chinese PUD test set."""

import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path

from pos.annotation import HERE
from pos.segments import analyze, conllu_sentences, decode, scores
from word_context import MODEL, read
from .correct import DATA, load, project
from .evaluate import evaluate
from .heldout import oov
from .parallel import paired_interval
from .polyphones import examples
from .preferences import cue_texts
from .prepare import entries, script_tools, sha256, ud
from .teacher import read_rows
from .train import ROOT


def frozen(directory, name):
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    path = directory / name
    for f, checksum in report["dictionary_sha256"][name].items():
        if sha256(path / f) != checksum:
            raise ValueError("Dictionary changed after model selection")
    return path, report


def combined_checks(path, dev):
    """Check the final dictionary after merging the POS and lexical connections."""
    checks = evaluate(path, list(conllu_sentences(dev)))
    checks["contrast"].pop("misses")
    for name in ("dev", "test", "check", "probe"):
        gold = load(DATA / (name + ".txt"))
        checks["correction_" + name] = scores(gold, analyze(path, gold))
    return checks


def independent(directory, annotations, source):
    training = tuple(ud(directory / f"zh_{name}-ud-train.conllu") for name in ("gsd", "gsdsimp"))
    _, family = script_tools(source, training)
    used = set()
    families = []
    for path in annotations:
        accepted = {}
        for row in read_rows(path):
            if row["split"] == "train":
                if family(row["text"]) != row["family"]:
                    raise ValueError("Inconsistent sentence family")
                used.add(row["family"])
                if not row["issues"]:
                    accepted[row["family"]] = row["tokens"]
        families.append(accepted)
    if (not families[0].keys() < families[1].keys()
            or any(families[1][k] != row for k, row in families[0].items())):
        raise ValueError("The larger corpus must include all original training labels unchanged")
    for view in training:
        used.update(family("".join(t[0] for t in words)) for words in view.values())
    for split in ("dev", "test"):
        for name in ("gsd", "gsdsimp"):
            view = ud(directory / f"zh_{name}-ud-{split}.conllu")
            used.update(family("".join(t[0] for t in words)) for words in view.values())
    for part in ("train", "dev", "test"):
        used.update(family(text) for text, _, _ in examples(directory / "cpp", part))
    for f, column in (("short.txt", 0), ("contrasts.tsv", 0), ("frames.tsv", 4)):
        lines = (HERE / f).read_text(encoding="utf-8").splitlines()
        if f.endswith(".tsv"):
            lines = lines[1:]
        used.update(family(line.split("\t")[column]) for line in lines)
    used.update(family(text) for text in cue_texts())
    for path in DATA.glob("*.txt"):
        used.update(family("".join(words)) for words in load(path))

    pud = ud(directory / "zh_pud-ud-test.conllu")
    if not pud or not all(k.startswith(("pud/n", "pud/w")) for k in pud):
        raise ValueError("Expected the Chinese PUD test set")
    rows = {k: row for k, row in pud.items() if family("".join(t[0] for t in row)) not in used}
    if not rows:
        raise ValueError("No disjoint sentences")
    return rows, len(pud) - len(rows)


def compare(directory, small, large, annotations):
    source = entries()
    vocabulary = {word for row in source for word in row[:2]}
    rows, excluded = independent(directory, annotations, source)
    tokens = list(rows.values())
    gold = [[t[0] for t in line] for line in tokens]
    predictions = {"legacy": decode(gold, False), "short": decode(gold, True),
                   "bundled": decode(gold, True, bundled=True)}
    setups = {}
    for label, trial, path_input in (("small", small, annotations[0]), ("large", large, annotations[1])):
        for which in ("fixed", "selected"):
            path, report = frozen(trial, which)
            if report["annotations_sha256"] != sha256(path_input):
                raise ValueError("Annotations do not match the training run")
            predictions[f"{label}_{which}"] = analyze(path, gold)
        setups[label] = {"report_sha256": sha256(trial / "report.json"),
                         "selected": report["selected"], "fixed": report["fixed"],
                         "answers": report["answers_sha256"], "weight": report["weight"],
                         "training": report["training"]["1.0"]}
        with tempfile.TemporaryDirectory() as tmp:
            combined = Path(tmp) / "combined"
            setup = project(trial / "selected", combined, read())
            setups[label]["combined"] = {
                **setup, "checks": combined_checks(combined, directory / "zh_gsd-ud-dev.conllu"),
                "sha256": {f: sha256(combined / f) for f in report["dictionary_sha256"]["selected"]},
            }
            predictions[label + "_combined"] = analyze(combined, gold)
    for key in ("fixed", "answers", "weight"):
        if setups["small"][key] != setups["large"][key]:
            raise ValueError("Mismatched settings across training volumes")
    if not all(v["training"]["base_csv_sha256"] == sha256(ROOT / "cedict.csv") for v in setups.values()):
        raise ValueError("Mismatched base dictionary")
    metrics = {name: {**scores(gold, pred), "oov": oov(tokens, pred, vocabulary)}
               for name, pred in predictions.items()}
    comparisons = {}
    for a, b in (("legacy", "short"), ("short", "bundled"), ("legacy", "bundled"),
                 ("bundled", "large_combined"), ("small_combined", "large_combined"),
                 ("short", "small_selected"), ("short", "large_selected"),
                 ("small_fixed", "large_fixed"), ("small_selected", "large_selected")):
        x, y = predictions[a], predictions[b]
        comparisons[f"{b}_minus_{a}"] = {
            "changed": sum(u != v for u, v in zip(x, y, strict=True)),
            "delta": metrics[b]["f1"] - metrics[a]["f1"],
            "interval": paired_interval(gold, x, y)}
    return {"pud_sha256": sha256(directory / "zh_pud-ud-test.conllu"), "excluded": excluded,
            "model_sha256": sha256(MODEL), "matrix_sha256": sha256(ROOT / "matrix.def"),
            "domains": Counter("news" if key.startswith("pud/n") else "wiki" for key in rows),
            "setup": setups, "results": metrics, "paired": comparisons}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("small", type=Path)
    parser.add_argument("large", type=Path)
    parser.add_argument("annotations", nargs=2, type=Path, help="small and large screened annotations")
    args = parser.parse_args()
    print(json.dumps(compare(args.directory, args.small, args.large, args.annotations), indent=2))

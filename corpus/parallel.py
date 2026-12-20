"""Paired development trial of traditional/simplified training views."""

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from pos.segments import analyze, scores, spans
from pos.source import Source
from .evaluate import contextual, mix
from .evidence import complete_sentences
from .prepare import script_tools, sha256, ud
from .teacher import read_rows
from .train import fit


def views(row, family):
    """Try a second *view* of a checked training family without retokenization."""
    if row["split"] != "train" or row["issues"] or family(row["text"]) != row["family"]:
        raise ValueError("Expected a validated original training family")
    spellings = {field: "".join(t[field] for t in row["tokens"])
                 for field in ("traditional", "simplified")}
    if spellings["traditional"] == spellings["simplified"]:
        return None, "shared"
    if row["text"] not in spellings.values():
        return None, "mixed"
    key = "traditional" if row["text"] == spellings["simplified"] else "simplified"
    text = spellings[key]
    if family(text) != row["family"]:
        return None, "changed_family"
    if any(len(t[key]) != len(t["w"]) for t in row["tokens"]):
        return None, "changed_length"
    tokens = [{**t, "w": t[key]} for t in row["tokens"]]
    return {**row, "text": text, "tokens": tokens, "view": key}, key


def conditions(sentences, family):
    stats = Counter()
    twice, mirror, selective, repeat = [], [], [], []
    for row in sentences:
        other, status = views(row, family)
        stats[status] += 1
        twice.extend((row, row))
        mirror.extend((row, other or row))
        selective.append(row)
        repeat.append(row)
        if other:
            selective.append(other)
            repeat.append(row)
    # MeCab 0.996 sums log-loss and adds ||w||^2/(2*C). Doubling all
    # sentences and halving C keeps the minimizer under exact optimization.
    return stats, {"original": (sentences, 1.0), "repeat_changed": (repeat, 1.0),
                   "add_changed": (selective, 1.0), "twice": (twice, 0.5),
                   "paired": (mirror, 0.5)}


def paired_interval(reference, a, b, samples=2000):
    """Paired percentile bootstrap of micro F1(B) - micro F1(A) by sentence."""
    terms = []
    for ref, x, y in zip(reference, a, b, strict=True):
        truth = spans(ref)
        terms.append((len(truth & spans(x)), len(ref) + len(x), len(truth & spans(y)), len(ref) + len(y)))
    rng = random.Random(17)
    deltas = []
    for _ in range(samples):
        xa, na, xb, nb = map(sum, zip(*rng.choices(terms, k=len(terms))))
        deltas.append(2 * xb / nb - 2 * xa / na)
    deltas.sort()
    return [deltas[int(q * (samples-1))] for q in (0.025, 0.975)]


def paired_gold(directory, partition):
    paths = [directory / f"zh_{name}-ud-{partition}.conllu" for name in ("gsd", "gsdsimp")]
    a, b = map(ud, paths)
    if a.keys() != b.keys() or not all(k.startswith("zhgsd/" + partition) for k in a):
        raise ValueError("Unexpected parallel evaluation partition")
    gold = {label: [[t[0] for t in view[k]] for k in a]
            for label, view in (("hant", a), ("hans", b))}
    return gold, {p.name: sha256(p) for p in paths}


def study(source, args, records):
    train = tuple(ud(args.directory / f"zh_{name}-ud-train.conllu") for name in ("gsd", "gsdsimp"))
    _, family = script_tools(source.rows.values(), train)
    rows = list(complete_sentences(read_rows(args.annotations), source.rows.values()))
    stats, experiments = conditions(rows, family)
    gold, hashes = paired_gold(args.directory, "dev")
    groups = {family("".join(words)) for sentences in gold.values() for words in sentences}
    if any(r["family"] in groups for r in rows):
        raise ValueError("Training/evaluation family overlap")
    args.out.mkdir(parents=True, exist_ok=False)
    all_scores, predictions = {}, {}
    for name, (sentences, cost) in experiments.items():
        path = args.out / name
        setup = fit(source, sentences, records, path, cost, args.base_csv)
        mix(path, path / "mix", args.weight)
        all_scores[name] = {"setup": setup}
        predictions[name] = {}
        for mode in ("learned", "mix"):
            pred = {s: analyze(path / mode, texts) for s, texts in gold.items()}
            predictions[name][mode] = pred
            alignable = [(a, b) for a, b in zip(pred["hant"], pred["hans"])
                         if sum(map(len, a)) == sum(map(len, b))]
            all_scores[name][mode] = {s: scores(gold[s], words) for s, words in pred.items()}
            all_scores[name][mode]["same_spans"] = sum(spans(a) == spans(b) for a, b in alignable)
            all_scores[name][mode]["equal_length"] = len(alignable)
            all_scores[name][mode]["diagnostic"] = contextual(path / mode)["all"]
    differences = {}
    for a, b in (("repeat_changed", "add_changed"), ("twice", "paired")):
        for mode in ("learned", "mix"):
            for script, ref in gold.items():
                x, y = predictions[a][mode][script], predictions[b][mode][script]
                delta = all_scores[b][mode][script]["f1"] - all_scores[a][mode][script]["f1"]
                changes = sum(u != v for u, v in zip(x, y))
                differences[f"{b}-{a}/{mode}/{script}"] = {
                    "delta_f1": delta, "changed_sentences": changes,
                    "interval": paired_interval(ref, x, y) if changes else [0, 0]}
    return {"views": stats, "weight": args.weight, "dev_sha256": hashes,
            "scores": all_scores, "paired_differences": differences}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("annotations", type=Path)
    p.add_argument("directory", type=Path, help="r2.19 train and dev files for GSD and GSDSimp")
    p.add_argument("out", type=Path)
    p.add_argument("--weight", type=float, default=0.002)
    p.add_argument("--base-csv", type=Path, help="untagged dictionary with alternative reading costs")
    p.add_argument("--answers", type=Path)
    args = p.parse_args()
    source = Source.bundled()
    records = {}
    if args.answers:
        from pos.expand import pilot_keys, replay
        records = replay(args.answers, source, pilot_keys(source))
    result = study(source, args, records)
    (args.out / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(result["views"])
    print(json.dumps(result["paired_differences"], indent=2))

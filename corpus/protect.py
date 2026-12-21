"""Retrain segmentation with short-unit corrections and contrasting pairs from GSD train."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from pos.annotation import HERE
from pos.segments import analyze, conllu_sentences, spans
from .correct import DATA, TRAINING, experiment, load, spellings
from .prepare import entries, script_tools, sha256

ADDITIONS = DATA / "short-train.txt"
CONTRASTS = DATA / "short-contrast.txt"
CHECKS = [DATA / (n + ".txt") for n in ("dev", "short-dev", "test", "check", "probe", "short-check")]


def protective_pairs(reference, before, after, vocabulary, family, excluded):
    """Select adjacent gold words around a previously correct, now lost span.

    Both words must have matched the original segmentation exactly. Restrict
    the fragment to known Han words. Count a script family only once.
    """
    seen = set(excluded)
    pairs = []
    for words, old, new in zip(reference, before, after, strict=True):
        if "".join(words) != "".join(old) or "".join(words) != "".join(new):
            raise ValueError("Segmentation changed the source text")
        if old == new:
            continue
        aligned, original, changed = sorted(spans(words)), spans(old), spans(new)
        for i, span in enumerate(aligned):
            if span not in original or span in changed or len(words[i]) < 2:
                continue
            for j in (i - 1, i + 1):
                if not 0 <= j < len(words) or aligned[j] not in original:
                    continue
                left = min(i, j)
                pair = words[left:left + 2]
                text = "".join(pair)
                if not re.fullmatch(r"[\u3400-\u9fff]+", text) or any(w not in vocabulary for w in pair):
                    continue
                key = family(text)
                if key not in seen:
                    seen.add(key)
                    pairs.append(pair)
    return pairs


def overlap(words, before, after):
    counts = Counter()
    for gold, old, new in zip(words, before, after, strict=True):
        expected, x, y = spans(gold), spans(old), spans(new)
        counts["lost"] += len((x & expected) - y)
        counts["gained"] += len((y & expected) - x)
    return counts


def summary(report):
    """Never include fragments from the source corpus in the published report."""
    output = {k: report[k] for k in ("cost", "factor", "model_sha256", "replaced", "changes", "excluded")}
    for stage in ("before", "after"):
        results = report[stage]
        metrics = {name: {k: v for k, v in values.items() if k != "misses"}
                   for name, values in results["metrics"].items()}
        output[stage] = {"metrics": metrics, "setup": results["setup"]}
    return output


def build(directory, out):
    source = entries()
    _, family = script_tools(source)
    train = directory / "zh_gsd-ud-train.conllu"
    dev = directory / "zh_gsd-ud-dev.conllu"
    masked = [directory / f"zh_{name}-ud-{split}.conllu" for name in ("gsd", "gsdsimp")
              for split in ("dev", "test")] + [directory / "zh_pud-ud-test.conllu"]
    # Development and test sentences are used only for exclusions here.
    blocked = {family("".join(words)) for path in masked for words in conllu_sentences(path)}
    local = [*TRAINING, ADDITIONS, CONTRASTS, *CHECKS, HERE / "short.txt"]
    blocked.update(family("".join(words)) for path in local for words in load(path))
    gsd = list(conllu_sentences(train))
    if not gsd:
        raise ValueError("GSD training data missing")
    out.mkdir(parents=True, exist_ok=False)
    initial = out / "initial"
    a = experiment(initial, TRAINING, CHECKS[:2], dev, 5.0, 1.5, [ADDITIONS])
    before, after = (analyze(initial / name, gsd) for name in ("before", "after"))
    pairs = protective_pairs(gsd, before, after, spellings(source), family, blocked)
    if not pairs:
        raise ValueError("No contrasting pairs found in the training sentences")
    path = out / "gsd-pairs.txt"
    path.write_text("".join(" ".join(p) + "\n" for p in pairs), encoding="utf-8")
    refined = out / "refined"
    b = experiment(refined, TRAINING, CHECKS, dev, 5.0, 1.5, [ADDITIONS, path, CONTRASTS])
    result = {
        "inputs": {p.name: sha256(p) for p in (train, *masked, *local)},
        "training_sentences": len(gsd), "pair_count": len(pairs), "pair_sha256": sha256(path),
        "initial": summary(a), "refined": summary(b),
        "training_tokens": {"initial": overlap(gsd, before, after),
                            "refined": overlap(gsd, before, analyze(refined / "after", gsd))},
    }
    (out / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory with GSD, GSDSimp and PUD files")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    report = build(args.directory, args.out)
    print("GSD train pairs", report["pair_count"])
    for stage in ("initial", "refined"):
        print(stage, "GSD train", report["training_tokens"][stage])
        print(stage, "GSD dev", report[stage]["changes"]["gsd"])
        for name, item in report[stage]["after"]["metrics"].items():
            print(name, item["exact"], "/", item["sentences"], item["f1"])

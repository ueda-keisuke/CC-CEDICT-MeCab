"""Score first-choice MeCab boundaries and UPOS labels on the same character spans."""

import argparse
import csv
import json
import os
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from .prepare import sha256, ud


def predict(directory, sentences):
    texts = ["".join(w for w, *_ in s) for s in sentences]
    result = subprocess.run(["mecab", "-r", os.devnull, "-d", str(directory), "-Oinspect"],
                            input="".join(t + "\n" for t in texts), capture_output=True,
                            encoding="utf-8", check=True)
    tokens = []
    index = 0
    for line in result.stdout.splitlines():
        if line == "EOS":
            if index >= len(texts) or "".join(w for w, _ in tokens) != texts[index]:
                raise ValueError("MeCab changed a sentence")
            yield tokens
            tokens = []
            index += 1
        else:
            word, fields = line.split("\t", 1)
            tokens.append((word, fields.split(",", 1)[0]))
    if tokens or index != len(texts):
        raise ValueError("Missing MeCab sentence boundary")


def token_spans(tokens):
    start = 0
    for word, upos, *_ in tokens:
        if not word:
            raise ValueError("Empty token")
        end = start + len(word)
        yield (start, end), (word, upos)
        start = end


def measure(gold, predicted, options):
    """Labels must match exactly. UNK and * never count as a correctly predicted X."""
    confusion = Counter()
    counts = Counter()
    for wanted, actual in zip(gold, predicted, strict=True):
        if "".join(w for w, *_ in wanted) != "".join(w for w, *_ in actual):
            raise ValueError("Reference and prediction have different text")
        spans = dict(token_spans(actual))
        counts["sentences"] += 1
        counts["gold"] += len(wanted)
        counts["predicted"] += len(spans)
        exact = True
        correct = True
        for interval, (w, label) in token_spans(wanted):
            counts["tag_in_lexicon"] += label in options.get(w, ())
            if label == "PUNCT":
                counts["gold_punctuation"] += 1
                counts["registered_punctuation"] += "PUNCT" in options.get(w, ())
            if interval not in spans:
                exact = correct = False
                continue
            counts["same_span"] += 1
            if label != "PUNCT":
                counts["nonpunct_span"] += 1
            tag = spans[interval][1]
            if tag == label and tag not in ("UNK", "*"):
                counts["same_span_and_tag"] += 1
                if label == "PUNCT":
                    counts["correct_punctuation"] += 1
                    counts["correct_registered_punctuation"] += "PUNCT" in options.get(w, ())
            else:
                correct = False
                confusion[label, tag] += 1
        counts["exact_segmentation"] += exact
        counts["exact_labeled"] += correct
    if not counts["gold"]:
        raise ValueError("No reference tokens")
    total = counts["gold"] + counts["predicted"]
    labeled = counts["same_span_and_tag"]
    nonpunct = counts["gold"] - counts["gold_punctuation"]
    return {"counts": counts, "segmentation_f1": 2 * counts["same_span"] / total,
            "labeled_f1": 2 * labeled / total, "tag_recall": labeled / counts["gold"],
            "tag_precision": labeled / counts["predicted"] if counts["predicted"] else 0,
            "accuracy_on_aligned": labeled / counts["same_span"] if counts["same_span"] else None,
            "nonpunct_span_recall": counts["nonpunct_span"] / nonpunct if nonpunct else None,
            "nonpunct_labeled_recall": ((labeled - counts["correct_punctuation"]) / nonpunct
                                       if nonpunct else None),
            "top_aligned_errors": [{"reference": a, "prediction": b, "count": n}
                                   for (a, b), n in confusion.most_common(12)]}


def tag_options(directory):
    result = defaultdict(set)
    with (directory / "cedict.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            if row[4] not in ("*", "UNK"):
                result[row[0]].add(row[4])
    return result


def evaluate(directory, corpora):
    options = tag_options(directory)
    return {name: measure(rows, predict(directory, rows), options) for name, rows in corpora.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dictionary", type=Path)
    parser.add_argument("sources", type=Path, nargs="+", help="CoNLL-U development files")
    args = parser.parse_args()
    files = {path.name: list(ud(path).values()) for path in args.sources}
    if len(files) != len(args.sources):
        parser.error("Provide distinct corpus filenames")
    report = {"metrics": evaluate(args.dictionary, files),
              "inputs": {p.name: sha256(p) for p in args.sources},
              "dictionary": {name: sha256(args.dictionary / name)
                             for name in ("cedict.csv", "matrix.def", "sys.dic", "unk.dic", "matrix.bin")}}
    print(json.dumps(report, indent=2))

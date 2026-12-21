"""Compare single-character reading priorities on the marked targets of CPP."""

import argparse
import json
import os
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from cedict_to_csv import convert
from .prepare import sha256
from .train import ROOT, compile_dictionary

MODES = ("source_order", "lexicon", "cpp")


def marked(sentence, label):
    fields = sentence.split("▁")
    if (len(fields) != 3 or len(fields[1]) != 1 or fields[1].isspace()
            or not re.fullmatch("(?:[a-z]|u:)+[1-5]", label)):
        raise ValueError("Expected a marked CPP character and a tone-number syllable")
    return "".join(fields), len(fields[0]), label


def examples(directory, split):
    paths = [directory / f"{split}.{kind}" for kind in ("sent", "lb")]
    with paths[0].open(encoding="utf-8") as sentences, paths[1].open(encoding="utf-8") as labels:
        return [marked(s.rstrip("\r\n"), p.rstrip("\r\n"))
                for s, p in zip(sentences, labels, strict=True)]


def hashes(directory, split):
    return {p.name: sha256(p) for p in [directory / f"{split}.{ext}" for ext in ("sent", "lb")]}


def build(directory, out):
    rows = examples(directory, "train")
    observed = defaultdict(Counter)
    for text, i, pin in rows:
        observed[text[i]][pin] += 1
    out.mkdir(exist_ok=False, parents=True)
    result = {"train": hashes(directory, "train"), "examples": len(rows),
              "characters": len(observed), "source": sha256(ROOT / "cedict_ts.u8"), "csv": {}}
    for mode in MODES:
        path = out / mode
        path.mkdir()
        for name in ("char.def", "unk.def", "dicrc"):
            shutil.copyfile(ROOT / name, path / name)
        (path / "matrix.def").write_text("1 1\n0 0 0\n", encoding="utf-8")
        with (ROOT / "cedict_ts.u8").open(encoding="utf-8") as f, (
                path / "cedict.csv").open("x", encoding="utf-8", newline="") as g:
            convert(f, g, source_order=mode == "source_order",
                    observed=observed if mode == "cpp" else None)
        result["csv"][mode] = sha256(path / "cedict.csv")
        compile_dictionary(out, mode)
    (out / "setup.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def nodes(text, analysis):
    """Align decoded surfaces to input character offsets, preserving spaces."""
    start = 0
    for line in analysis.splitlines():
        surface, fields = line.split("\t", 1)
        while start < len(text) and text[start].isspace() and not text.startswith(surface, start):
            start += 1
        if not surface or not text.startswith(surface, start):
            raise ValueError("Surface changed during CPP evaluation")
        end = start + len(surface)
        yield start, end, fields
        start = end
    if text[start:].strip():
        raise ValueError("Truncated CPP analysis")


def extract(text, i, analysis):
    """Map the marked code point to a syllable, preserving offsets across spaces."""
    selected = None
    lengths = []
    for start, end, fields in nodes(text, analysis):
        lengths.append((start, end))
        if start <= i < end:
            syllables = fields.split(",", 5)[4].casefold().split()
            reading = syllables[i-start] if len(syllables) == end - start else None
            selected = (reading, end - start)
    if selected is None:
        raise ValueError("Missing CPP target")
    return selected, lengths


def blocks(dictionary, rows):
    raw = subprocess.run(["mecab", "-r", os.devnull, "-d", str(dictionary), "-Ocedict"],
                         input="".join(row[0] + "\n" for row in rows),
                         encoding="utf-8", capture_output=True, check=True).stdout
    analyses = raw.split("EOS\n")
    if analyses.pop() or len(analyses) != len(rows):
        raise ValueError("Incorrect number of CPP analyses")
    return analyses


def predict(dictionary, rows):
    return [extract(text, i, block) for (text, i, _), block in zip(rows, blocks(dictionary, rows), strict=True)]


def standalone(dictionary, rows, *, batch=2048):
    """Take boundaries from the seed, but always take the marked reading from CPP."""
    if batch <= 0:
        raise ValueError("Expected a positive batch size")
    for start in range(0, len(rows), batch):
        sample = rows[start:start + batch]
        for row, ((_, length), _) in zip(sample, predict(dictionary, sample), strict=True):
            if length == 1:
                yield row


def score(rows, guesses, baseline):
    right = Counter()
    total = Counter()
    missing = improved = lost = 0
    for (_, _, gold), (pin, size), (previous, _) in zip(rows, guesses, baseline, strict=True):
        group = "single" if size == 1 else "multi"
        for kind in (group, "all"):
            total[kind] += 1
            right[kind] += pin == gold
        missing += pin in ("", "*", None)
        improved += previous != gold and pin == gold
        lost += previous == gold and pin != gold
    return {"correct": right, "targets": total, "accuracy": right["all"] / total["all"],
            "unaligned": missing, "gained": improved, "lost": lost}


def family(text):
    return "".join(text.split())


def spelling_scores(source, reference, predicted):
    """Compare character substitutions only where the paired views align."""
    result = Counter()
    for a, b, p in zip(source, reference, predicted, strict=True):
        if len(a) != len(b):
            raise ValueError("Unaligned source pair")
        result["sentences"] += 1
        result["exact"] += b == p
        result["characters"] += len(a)
        result["changes"] += sum(x != y for x, y in zip(a, b))
        if len(a) != len(p):
            result["length_mismatches"] += 1
            continue
        for x, y, z in zip(a, b, p):
            result["correct"] += y == z
            result["correct_changes"] += x != y and y == z
            result["unnecessary_changes"] += x == y and y != z
    return result


def scripts(directory, models, candidate=None):
    from .parallel import paired_gold
    gold, hashes = paired_gold(directory, "dev")
    texts = {k: ["".join(words) for words in view] for k, view in gold.items()}
    if any(c.isspace() for rows in texts.values() for s in rows for c in s):
        raise ValueError("Expected whitespace-free source text")
    result = {"sha256": hashes}
    for fmt, start, end in (("traditional", "hans", "hant"), ("simplified", "hant", "hans")):
        result[fmt] = {}
        dictionaries = {mode: models / mode for mode in MODES}
        if candidate:
            dictionaries["candidate"] = candidate
        for mode, dictionary in dictionaries.items():
            text = "\n".join(texts[start]) + "\n"
            raw = subprocess.run(["mecab", "-r", os.devnull, "-d", str(dictionary), "-O" + fmt],
                                 input=text, encoding="utf-8", capture_output=True, check=True).stdout
            predictions = [line.replace(" ", "") for line in raw.splitlines()]
            result[fmt][mode] = spelling_scores(texts[start], texts[end], predictions)
    return result


def evaluate(directory, models, split, candidate=None):
    config = json.loads((models / "setup.json").read_text(encoding="utf-8"))
    if config["train"] != hashes(directory, "train"):
        raise ValueError("Training set changed after compilation")
    other = ["train"] if split == "dev" else ["train", "dev"]
    used = {family(row[0]) for name in other for row in examples(directory, name)}
    rows = examples(directory, split)
    keep = [i for i, row in enumerate(rows) if family(row[0]) not in used]
    result = {"setup": config, "split": split, "sha256": hashes(directory, split),
              "excluded_from_disjoint": len(rows) - len(keep), "full": {}, "disjoint": {}}
    dictionaries = {mode: models / mode for mode in MODES}
    if candidate:
        dictionaries["candidate"] = candidate
    for mode, dictionary in dictionaries.items():
        if mode in MODES and sha256(dictionary / "cedict.csv") != config["csv"][mode]:
            raise ValueError("Dictionary changed after compilation")
        guesses, spans = zip(*predict(dictionary, rows))
        if mode == "source_order":
            baseline, reference = guesses, spans
        if mode == "candidate":
            result["changed_spans"] = sum(x != y for x, y in zip(spans, reference, strict=True))
        elif spans != reference:
            raise ValueError("Reading priorities changed segmentation")
        result["full"][mode] = score(rows, guesses, baseline)
        result["disjoint"][mode] = score([rows[i] for i in keep], [guesses[i] for i in keep],
                                          [baseline[i] for i in keep])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "dev", "test", "scripts"))
    parser.add_argument("directory", type=Path, help="CPP folder or paired UD dev folder for scripts")
    parser.add_argument("models", type=Path, help="isolated build directory")
    parser.add_argument("--candidate", type=Path, help="also measure a separately compiled dictionary")
    args = parser.parse_args()
    if args.action == "build":
        report = build(args.directory, args.models)
    elif args.action == "scripts":
        report = scripts(args.directory, args.models, args.candidate)
    else:
        report = evaluate(args.directory, args.models, args.action, args.candidate)
    print(json.dumps(report, indent=2))

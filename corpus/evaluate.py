"""Compare MeCab costs on development data, including contextual readings."""
import argparse
import csv
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from pos.annotation import HERE, features
from pos.segments import analyze, conllu_sentences, scores
from .teacher import contrasts
from .train import compile_dictionary


def contextual(directory):
    rows = list(contrasts())
    text = "".join(row["text"] + "\n" for row in rows)
    output = subprocess.run(["mecab", "-r", os.devnull, "-d", str(directory), "-Oinspect"],
                            input=text, capture_output=True, encoding="utf-8", check=True)
    parsed = output.stdout.split("EOS\n")
    if len(parsed) != len(rows) + 1 or parsed[-1]:
        raise ValueError("Invalid MeCab response")
    result = dict(total=len(rows), boundaries=0, pinyin=0, pos_form=0, all=0)
    misses = []
    for row, sentence in zip(rows, parsed):
        exp = row["expected"]
        wanted = features(exp["tag"], exp["form"])
        start = 0
        match = None
        for line in sentence.splitlines():
            w, raw = line.split("\t", 1)
            if not row["text"].startswith(w, start):
                raise ValueError("Text changed during evaluation")
            if (start, w) == (exp["start"], exp["w"]):
                match = next(csv.reader([raw]))
            start += len(w)
        if start != len(row["text"]):
            raise ValueError("Text truncated during evaluation")
        if match:
            pos, pin = tuple(match[:4]) == wanted, match[4] == exp["pinyin"]
            result["boundaries"] += 1
            result["pinyin"] += pin
            result["pos_form"] += pos
            result["all"] += pos and pin
            if pos and pin:
                continue
        misses.append({"id": row["id"], "actual": match[:5] if match else None})
    return {**result, "misses": misses}


def evaluate(directory, gold):
    local = [line.split() for line in (HERE / "short.txt").read_text(encoding="utf-8").splitlines()]
    return {"dev": scores(gold, analyze(directory, gold)),
            "short": scores(local, analyze(directory, local)), "contrast": contextual(directory)}


def scaled(cost):
    return max(-32768, min(32767, round(cost)))


def mix(parent, out, weight, *, reading_penalties=None):
    """Add a scaled CRF term to the short-unit prior, retaining connection IDs."""
    if not 0 <= weight <= 1:
        raise ValueError("Expected a residual weight from 0 to 1")
    out.mkdir()
    learned = parent / "learned"
    for name in ("char.def", "dicrc", "pos-id.def", "left-id.def", "right-id.def"):
        shutil.copyfile(learned / name, out / name)
    for name in ("unk.def", "cedict.csv"):
        with (parent / "seed" / name).open(encoding="utf-8", newline="") as f, (
                learned / name).open(encoding="utf-8", newline="") as g, (
                out / name).open("x", encoding="utf-8", newline="") as h:
            writer = csv.writer(h, lineterminator="\n")
            for base, fitted in zip(csv.reader(f), csv.reader(g), strict=True):
                if base[0] != fitted[0] or base[4:] != fitted[4:]:
                    raise ValueError("Dictionary rows do not align")
                cost = int(base[3]) + weight * int(fitted[3])
                if reading_penalties and name == "cedict.csv" and len(base[0]) == 1:
                    cost += reading_penalties.get((base[0], base[9], base[10], base[8]), 0)
                fitted[3] = scaled(cost)
                writer.writerow(fitted)
    with (learned / "matrix.def").open(encoding="utf-8") as f, (
            out / "matrix.def").open("x", encoding="utf-8") as g:
        g.write(next(f))
        for line in f:
            left, right, cost = line.split()
            print(left, right, scaled(weight * int(cost)), file=g)
    compile_dictionary(out.parent, out.name)


def measure(trial, gold, weights, out):
    out.mkdir(exist_ok=False, parents=True)
    results = {}
    for name in ("seed", "learned"):
        results[name] = evaluate(trial / name, gold)
    best = "seed"
    for weight in weights:
        label = f"plus-{weight}"
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            path = Path(tmp) / "mix"
            mix(trial, path, weight)
            score = results[label] = evaluate(path, gold)
            if (score["short"]["exact"] == results["seed"]["short"]["sentences"]
                    and score["dev"]["f1"] > results[best]["dev"]["f1"]):
                best = label
                shutil.copytree(path, out / "selected", dirs_exist_ok=True)
    if best == "seed":
        shutil.copytree(trial / "seed", out / "selected")
    report = {"selected": best, "results": results}
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trial", type=Path)
    p.add_argument("dev", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--weights", type=float, nargs="+",
                   default=[0.0005, 0.001, 0.002, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25])
    args = p.parse_args()
    report = measure(args.trial, list(conllu_sentences(args.dev)), args.weights, args.output)
    for name, score in report["results"].items():
        print(name, score["dev"]["f1"], score["short"]["exact"],
              {k: v for k, v in score["contrast"].items() if k != "misses"})
    print("selected", report["selected"])

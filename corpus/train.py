"""Build an isolated MeCab CRF experiment. Never edit the distribution dictionary."""

import argparse
import csv
import json
import math
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from pos.annotation import HERE, features
from pos.paired import supported_reference
from pos.source import Source
from word_context import contexts, read
from .aligned import align
from .evidence import complete_sentences
from .prepare import sha256
from .punctuation import prefer_known_marks, supplement
from .teacher import read_rows, write_corpus

ROOT = HERE.parent
CONFIG = Path(__file__).parent


def candidates(sentences, records):
    tags = defaultdict(set)
    punctuation = set()
    for row in sentences:
        for t in row["tokens"]:
            if t["tag"] == "PUNCT":
                punctuation.add(t["w"])
                if row.get("source") == "gsd-train-punctuation" and t["w"] in ("！", "？"):
                    # Also register the narrow spelling, without duplicating the teacher.
                    punctuation.add({"！": "!", "？": "?"}[t["w"]])
            else:
                tags[t["entry"]].add(features(t["tag"], t["form"]))
    for key, record in records.items():
        if suggestion := supported_reference(record, records):
            tags[key].add(features(suggestion["tag"], suggestion["form"]))
        for item in record["pos"]["analyses"]:
            if (len(record["entry"]["traditional"]) < 2
                    and item["form"] in ("SEP", "IDIOM", "PHRASE")):
                continue
            tags[key].add(features(item["tag"], item["form"]))
    return tags, punctuation


def symbol_cost(unknown):
    """Read the prior of the competing SYMBOL node before adding learned terms."""
    with unknown.open(encoding="utf-8", newline="") as f:
        rows = [row for row in csv.reader(f) if row and row[0] == "SYMBOL"]
    if len(rows) != 1 or len(rows[0]) < 4 or not -32768 <= int(rows[0][3]) <= 32767:
        raise ValueError("Expected one SYMBOL prior in unk.def")
    return int(rows[0][3])


def write_seed(path, source, sentences, records, base_csv=None, *, keep_connections=False,
               punctuation_cost=-400, tag_numbers=False):
    tags, punctuation = candidates(sentences, records)
    counts = Counter()
    seen = set()
    model = ROOT / "corpus/corrections/model.tsv"
    ids = contexts(read(model))[0] if base_csv is None and model.is_file() else {}
    with (base_csv or ROOT / "cedict.csv").open(encoding="utf-8", newline="") as f, (
            path / "cedict.csv").open("x", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        for row in csv.reader(f):
            if (len(row) != 12 or row[1:3] not in (["0", "0"], [str(ids.get(row[0], 0))] * 2)
                    or row[4:8] != ["*"] * 4
                    or not -32768 <= int(row[3]) <= 32767):
                raise ValueError("Expected untagged base CSV with valid costs and known context IDs")
            if not keep_connections:
                # Generated POS context IDs are independent of the segmentation
                # correction model. Apply that model once, after POS training.
                row[1:3] = ["0", "0"]
            key = source.ids.get((row[9], row[10], row[8]))
            if (key is None or row[11] != source.rows[key][3] or row[0] not in source.rows[key][:2]
                    or (key, row[0]) in seen):
                raise ValueError("Regenerate cedict.csv for this source")
            seen.add((key, row[0]))
            counts["base"] += 1
            if key not in tags:
                writer.writerow(row)
                counts["untagged"] += 1
            else:
                for fields in sorted(tags[key]):
                    writer.writerow([*row[:4], *fields, *row[8:]])
                    counts["tagged"] += 1
        if len(seen) != sum(1 + (t != s) for t, s, *_ in source.rows.values()):
            raise ValueError("Incomplete base CSV")
        for w in sorted(punctuation):
            writer.writerow([w, 0, 0, punctuation_cost, *features("PUNCT", "WORD"), "*", w, w, "*"])
        counts["punctuation"] = len(punctuation)
    shutil.copyfile(ROOT / "char.def", path / "char.def")
    if keep_connections:
        shutil.copyfile(ROOT / "matrix.def", path / "matrix.def")
    else:
        (path / "matrix.def").write_text("1 1\n0 0 0\n", encoding="utf-8")
    for name in ("rewrite.def", "feature.def"):
        shutil.copyfile(CONFIG / name, path / name)
    shutil.copyfile(HERE / "pos-id.def", path / "pos-id.def")
    dicrc = (ROOT / "dicrc").read_text(encoding="utf-8")
    dicrc = re.sub(r"; If the analysis.*?^eval-size = 4$", "; Match POS, reading and both spellings.\neval-size = 7",
                   dicrc, flags=re.MULTILINE | re.DOTALL)
    if "\neval-size = 7\n" not in dicrc:
        raise ValueError("Unexpected evaluation settings")
    dicrc += ("\nnode-format-spans = %m\\t\nunk-format-spans = %m\\t\n"
              "bos-format-spans =\neos-format-spans = \\n\n"
              "node-format-inspect = %m\\t%H\\n\nunk-format-inspect = %m\\t%H\\n\n"
              "bos-format-inspect =\neos-format-inspect = EOS\\n\n")
    (path / "dicrc").write_text(dicrc, encoding="utf-8")
    with (ROOT / "unk.def").open(encoding="utf-8") as f, (
            path / "unk.def").open("x", encoding="utf-8") as out:
        for row in csv.reader(f):
            pos = (features("NUM.CARD", "WORD") if tag_numbers and row[0] == "NUMERIC"
                   else ("UNK", "*", "*", "*"))
            print(",".join([*row[:4], *pos, "*", "*", "*", "*"]), file=out)
    return counts


def run(directory, label, command):
    log = directory / (label + ".log")
    with log.open("wb") as f:
        subprocess.run(command, stdout=f, stderr=subprocess.STDOUT, cwd=directory, check=True)
    return log


def compile_dictionary(parent, name):
    run(parent, "compile-" + name,
        ["mecab-dict-index", "-d", name, "-o", name, "-f", "utf-8", "-t", "utf-8"])


def validate_generation(seed, learned):
    sizes, *matrix = (learned / "matrix.def").read_text(encoding="utf-8").splitlines()
    lsize, rsize = map(int, sizes.split())
    if len(matrix) != lsize * rsize:
        raise ValueError("Incomplete connection matrix")
    nonzero = sum(int(line.split()[2]) != 0 for line in matrix)
    nonzero_costs = 0
    with (seed / "cedict.csv").open(encoding="utf-8", newline="") as f, (
            learned / "cedict.csv").open(encoding="utf-8", newline="") as g:
        for x, y in zip(csv.reader(f), csv.reader(g), strict=True):
            if x[0] != y[0] or x[4:] != y[4:]:
                raise ValueError(f"MeCab changed the lexical data for {x[0]}")
            if not (0 < int(y[1]) < lsize and 0 < int(y[2]) < rsize):
                raise ValueError("Connection ID outside matrix")
            nonzero_costs += int(y[3]) != 0
    if not nonzero or not nonzero_costs:
        raise ValueError("No learned connection or word costs")
    return dict(dimensions=[lsize, rsize], nonzero_connections=nonzero,
                nonzero_word_costs=nonzero_costs)


def train(source, annotations, records, out, cost, base_csv=None, *,
          balance_punctuation=False, punctuation_train=None, aligned=False):
    sentences = list(complete_sentences(read_rows(annotations), source.rows.values()))
    return fit(source, sentences, records, out, cost, base_csv,
               balance_punctuation=balance_punctuation, punctuation_train=punctuation_train, aligned=aligned)


def fit(source, sentences, records, out, cost, base_csv=None, *,
        balance_punctuation=False, punctuation_train=None, aligned=False):
    """Fit already checked sentences. Only parallel.py intentionally repeats families."""
    if not math.isfinite(cost) or cost <= 0:
        raise ValueError("Cost must be finite and positive")
    if not sentences:
        raise ValueError("No complete training sentences")
    fragments, metadata = supplement(punctuation_train)
    training = [*sentences, *fragments]
    tag_numbers = False
    if aligned:
        tags, punctuation = candidates(training, records)
        extra, stats = align(punctuation_train, source, sentences, tags, punctuation)
        training.extend(extra)
        numbers = stats["digit_upos"]
        tag_numbers = numbers["NUM"] * 2 > sum(numbers.values())
        metadata.update(stats, tag_numbers=tag_numbers)
    out.mkdir(parents=True, exist_ok=False)
    seed, learned = out / "seed", out / "learned"
    seed.mkdir()
    learned.mkdir()
    write_corpus(out / "train.txt", training)
    prior = symbol_cost(ROOT / "unk.def") if balance_punctuation else -400
    counts = write_seed(seed, source, training, records, base_csv,
                        punctuation_cost=prior, tag_numbers=tag_numbers)
    if balance_punctuation and fragments:
        prefer_known_marks(seed / "char.def")
    compile_dictionary(out, "seed")
    log = run(out, "train", ["mecab-cost-train", "-d", "seed", "-p", "1", "-c", str(cost),
                             "train.txt", "model"])
    if b"adding virtual node" in log.read_bytes():
        raise ValueError(f"Missing seed candidates. Inspect {log}")
    run(out, "generate", ["mecab-dict-gen", "-d", "seed", "-o", "learned", "-m", "model"])
    shutil.copyfile(seed / "pos-id.def", learned / "pos-id.def")
    stats = validate_generation(seed, learned)
    compile_dictionary(out, "learned")
    return {**stats, **metadata, "cost": cost, "sentences": len(sentences),
            "punctuation_cost": prior,
            "tokens": sum(len(r["tokens"]) for r in sentences), "csv": counts,
            "train_sha256": sha256(out / "train.txt"),
            "base_csv_sha256": sha256(base_csv or ROOT / "cedict.csv")}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("annotations", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cost", type=float, default=1.0)
    p.add_argument("--balance-punctuation", action="store_true",
                   help="give observed punctuation the same prior as unknown SYMBOL nodes")
    p.add_argument("--punctuation-train", type=Path, nargs="+", help="GSD train view(s) for punctuation")
    p.add_argument("--aligned", action="store_true", help="also learn from unique lexical matches in both views")
    p.add_argument("--base-csv", type=Path, help="untagged dictionary with alternative reading costs")
    p.add_argument("--answers", type=Path, help="also include validated lexical candidates (JSONL or JSONL.gz)")
    p.add_argument("--scope", choices=("pilot", "available", "all"), default="pilot",
                   help="which lexical answers to require when using --answers")
    args = p.parse_args()
    source = Source.bundled()
    records = {}
    if args.answers:
        from pos.expand import scoped_answers
        records = scoped_answers(args.answers, source, args.scope)
    stats = train(source, args.annotations, records, args.out, args.cost, args.base_csv,
                  balance_punctuation=args.balance_punctuation, punctuation_train=args.punctuation_train,
                  aligned=args.aligned)
    if args.answers:
        stats["pilot_sha256" if args.scope == "pilot" else "answers_sha256"] = sha256(args.answers)
    (args.out / "report.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, indent=2))

"""Choose a CRF regularization and reading penalty on development documents only."""

import argparse
import json
import math
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from pos.expand import scoped_answers
from pos.segments import conllu_sentences
from pos.source import Source
from short_units import reading_ranks
from .evaluate import evaluate, mix
from .evidence import complete_sentences
from .polyphones import examples, family, hashes, predict, score, standalone
from .preferences import cue_rows, fit as fit_preferences
from .prepare import sha256, ud
from .tags import measure as tag_metrics, predict as predict_tags
from .teacher import read_rows
from .train import fit

# The mixing weight was selected in the first short-unit experiment. Hold it
# constant while varying CRF regularization and the strength of lexical evidence.
WEIGHT = 0.002
COSTS = (0.1, 1.0, 10.0)
SCALES = (0.0, 0.5, 1.0, 2.0)
FIXED = "C1.0-reading0.0"


def log_penalties(entries, cpp_training=()):
    """Add-one log ratios. Optionally include only the explicitly marked train characters."""
    observations = defaultdict(Counter)
    for text, i, pin in cpp_training:
        observations[text[i]][pin] += 1
    entries = list(entries)
    result = {}
    for word, ranked in reading_ranks(entries):
        (_, best), _ = ranked[-1]
        for (_, count), key in ranked[:-1]:
            result[(word, *key)] = math.log((best + 1) / (count + 1))
    if observations:
        candidates = defaultdict(list)
        for traditional, simplified, pin, _ in entries:
            if len(traditional) == len(simplified) == 1:
                for w in {traditional, simplified} & observations.keys():
                    candidates[w].append((w, traditional, simplified, pin))
        for w, keys in candidates.items():
            counts = {k: observations[w][k[3].casefold()] for k in keys}
            if len(keys) < 2 or max(counts.values()) < 2:
                continue
            scores = {k: 2 * math.log1p(n) - result.get(k, 0) for k, n in counts.items()}
            maximum = max(scores.values())
            result.update({k: maximum - value for k, value in scores.items()})
    return result


def eligible(candidate, seed):
    """Retain the short examples and reject a regression on either dev set."""
    return (candidate["short"]["exact"] == candidate["short"]["sentences"]
            and candidate["dev"]["f1"] >= seed["dev"]["f1"]
            and candidate.get("labeled_f1", 0) >= seed.get("labeled_f1", 0)
            and candidate["cpp"]["accuracy"] >= seed["cpp"]["accuracy"])


def rank(stats):
    if "labeled_f1" in stats:
        return ((stats["dev"]["f1"] + stats["labeled_f1"] + stats["cpp"]["accuracy"]) / 3,
                stats["dev"]["f1"], stats["cpp"]["accuracy"])
    return stats["dev"]["f1"], stats["cpp"]["accuracy"]


def measure(path, gold, cpp, tagged=None):
    metrics = evaluate(path, gold)
    metrics["contrast"].pop("misses")
    guesses = [p for p, _ in predict(path, cpp)]
    agreement = score(cpp, guesses, guesses)
    metrics["cpp"] = {k: v for k, v in agreement.items() if k not in ("gained", "lost")}
    if tagged is not None:
        tags = tag_metrics(tagged, predict_tags(path, tagged), {})
        if tags["segmentation_f1"] != metrics["dev"]["f1"]:
            raise ValueError("Tag and segmentation scorers disagree on boundaries")
        metrics["labeled_f1"] = tags["labeled_f1"]
        metrics["nonpunct_labeled_recall"] = tags["nonpunct_labeled_recall"]
    return metrics


def study(directory, annotations, answers, out, *, scope="pilot", balance_punctuation=False,
          punctuation_train=None, base_csv=None, aligned=False, cpp_prior=False, cpp_single=False,
          disambiguate=False):
    if cpp_prior and cpp_single:
        raise ValueError("Choose one CPP training subset")
    if disambiguate and not (aligned and cpp_single):
        raise ValueError("--disambiguate needs --aligned and --cpp-single")
    source = Source.bundled()
    records = scoped_answers(answers, source, scope)
    rows = list(complete_sentences(read_rows(annotations), source.rows.values()))
    dev = directory / "zh_gsd-ud-dev.conllu"
    gold = list(conllu_sentences(dev))
    folder = directory / "cpp"
    training_rows = examples(folder, "train")
    used = {family(text) for text, _, _ in training_rows}
    used.update(family(r["text"]) for r in rows)
    if disambiguate:
        used.update(family(text) for text, *_ in cue_rows())
    cpp = [r for r in examples(folder, "dev") if family(r[0]) not in used]
    if not cpp or not gold:
        raise ValueError("Missing development examples")
    tagged = list(ud(dev).values()) if aligned else None
    out.mkdir(parents=True, exist_ok=False)
    scores, training = {}, {}
    selected = "seed"
    for cost in COSTS:
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            trial = Path(tmp) / "trial"
            training[str(cost)] = fit(source, rows, records, trial, cost, base_csv,
                                      balance_punctuation=balance_punctuation,
                                      punctuation_train=punctuation_train, aligned=aligned)
            if not scores:
                observed = training_rows if cpp_prior else []
                if cpp_single:
                    observed = list(standalone(trial / "seed", training_rows))
                    if not observed:
                        raise ValueError("No standalone CPP training targets")
                evidence = log_penalties(source.rows.values(), observed)
                scores["seed"] = measure(trial / "seed", gold, cpp, tagged)
                if not eligible(scores["seed"], scores["seed"]):
                    raise ValueError("Seed no longer preserves the short units")
                shutil.copytree(trial / "seed", out / "selected")
            for scale in SCALES:
                label = f"C{cost}-reading{scale}"
                penalties = {k: scale * v for k, v in evidence.items()} if scale else {}
                with tempfile.TemporaryDirectory(dir=tmp) as branch:
                    candidate = Path(branch) / "mix"
                    mix(trial, candidate, WEIGHT, reading_penalties=penalties)
                    stats = scores[label] = measure(candidate, gold, cpp, tagged)
                    if label == FIXED:
                        shutil.copytree(candidate, out / "fixed")
                    if eligible(stats, scores["seed"]) and rank(stats) > rank(scores[selected]):
                        selected = label
                        shutil.copytree(candidate, out / "selected", dirs_exist_ok=True)

    extra = {}
    if disambiguate and selected != "seed":
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            candidate = Path(tmp) / "candidate"
            metadata = fit_preferences(out / "selected", candidate, source, punctuation_train, training_rows)
            label = selected + "-context"
            stats = scores[label] = measure(candidate, gold, cpp, tagged)
            base = scores[selected]
            extra["preferences"] = {"base": selected, **metadata}
            if (eligible(stats, scores["seed"]) and rank(stats) > rank(base)
                    and stats["cpp"]["accuracy"] >= base["cpp"]["accuracy"]
                    and stats["labeled_f1"] >= base["labeled_f1"]
                    and stats["contrast"]["all"] >= base["contrast"]["all"]):
                (out / "selected").rename(out / "before-context")
                shutil.copytree(candidate, out / "selected")
                selected = label
    result = {**extra, "scope": scope, "lexical_entries": len(records), "aligned": aligned,
              "cpp_prior": cpp_prior or cpp_single, "cpp_single": cpp_single,
              "cpp_train": len(training_rows), "cpp_observed": len(observed),
              "weight": WEIGHT, "answers_sha256": sha256(answers), "annotations_sha256": sha256(annotations),
              "dev_sha256": {dev.name: sha256(dev), **hashes(folder, "train"), **hashes(folder, "dev")},
              "training": training, "scores": scores, "selected": selected, "fixed": FIXED,
              "dictionary_sha256": {k: {f: sha256(out / k / f) for f in
                                        ("cedict.csv", "matrix.def", "sys.dic", "char.bin", "unk.dic",
                                         "matrix.bin", "dicrc")}
                                    for k in ("fixed", "selected")}}
    (out / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="UD dev file and cpp/ directory")
    parser.add_argument("annotations", type=Path, help="screened sentence annotations")
    parser.add_argument("answers", type=Path, help="validated lexical answers (JSONL or JSONL.gz)")
    parser.add_argument("out", type=Path)
    parser.add_argument("--scope", choices=("pilot", "available", "all"), default="pilot")
    parser.add_argument("--base-csv", type=Path, help="untagged dictionary with trained word costs")
    parser.add_argument("--balance-punctuation", action="store_true",
                        help="give observed punctuation the same prior as unknown SYMBOL nodes")
    parser.add_argument("--punctuation-train", type=Path, nargs="+", help="GSD train view(s) for punctuation")
    parser.add_argument("--aligned", action="store_true", help="train on unique matches and score joint UPOS F1")
    parser.add_argument("--disambiguate", action="store_true", help="compare additional homograph context costs")
    cpp = parser.add_mutually_exclusive_group()
    cpp.add_argument("--cpp-prior", action="store_true", help="use CPP train counts for ambiguous readings")
    cpp.add_argument("--cpp-single", action="store_true", help="use CPP train targets decoded as one-character words")
    args = parser.parse_args()
    report = study(args.directory, args.annotations, args.answers, args.out, scope=args.scope,
                   balance_punctuation=args.balance_punctuation, punctuation_train=args.punctuation_train,
                   base_csv=args.base_csv, aligned=args.aligned, cpp_prior=args.cpp_prior, cpp_single=args.cpp_single,
                   disambiguate=args.disambiguate)
    for name, row in report["scores"].items():
        print(name, row["short"]["exact"], row["dev"]["f1"], row["cpp"]["accuracy"], row["contrast"]["all"])
    print("selected", report["selected"])

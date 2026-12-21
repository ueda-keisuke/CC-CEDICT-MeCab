"""Learn word costs for intact idioms, indivisible names and attested short units."""
import argparse
import csv
import json
import re
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from pos.expand import scoped_answers
from pos.paired import supported_reference
from pos.segments import analyze
from pos.source import Source
from short_units import FIXED, PLACE_SUFFIXES, aligned, attested_units
from .correct import DATA, learn, load, spellings
from .prepare import sha256, ud
from .train import ROOT, compile_dictionary

COST, FACTOR = 5.0, 1.5
WHOLE = DATA / "whole.txt"
DIVISIONS = DATA / "divisions.txt"
BOOSTS = (2.0, 2.5, 3.25)
FILES = ("dicrc", "char.def", "unk.def", "matrix.def", "pos-id.def")


def parts(word, cuts):
    return [word[i:j] for i, j in zip((0, *cuts), (*cuts, len(word)))]


def reviewed_entries(source, groups, words):
    """One training target per reciprocal, unambiguous pair, in either script."""
    if len(set(words)) != len(words) or any(len(word) < 3 for word in words):
        raise ValueError("Expected distinct headwords of at least three characters")
    words = set(words)
    matches = defaultdict(list)
    for key, (t, s, pin, _) in source.rows.items():
        for w in words.intersection((t, s)):
            if set(groups[w]) != {t, s} or groups[t] != groups[s] or not aligned(t, s, pin):
                raise ValueError(f"Ambiguous spelling or unaligned reading for {w}")
            matches[w].append(key)
    if any(len(matches[w]) != 1 for w in words):
        raise ValueError("Missing or ambiguous headword")
    result = {keys[0] for keys in matches.values()}
    if len(result) != len(words):
        raise ValueError("Both spellings given for a single training target")
    return result


def whole_words(source, groups, path=WHOLE):
    examples = load(path)
    if any(len(row) != 1 for row in examples):
        raise ValueError("Expected a single whole word per example")
    keys = reviewed_entries(source, groups, [row[0] for row in examples])
    return {k: ("whole", ()) for k in keys}


def state_names(source, groups, path=DIVISIONS):
    """Teach a boundary on the complete headword, never penalize 州 in a city name."""
    rows = load(path)
    if any(len(r) != 2 or r[1] != "州" for r in rows):
        raise ValueError("Expected one place name followed by 州")
    keys = reviewed_entries(source, groups, ["".join(r) for r in rows])
    result = {}
    for k in keys:
        t, s, pin, gloss = source.rows[k]
        cuts = (len(t) - 1,)
        stem, suffix = pin.rsplit(" ", 1)
        if (t[-1] != "州" or s[-1] != "州" or suffix.lower() != "zhou1" or not pin[0].isupper()
                or FIXED.search(gloss) or (t[:-1], s[:-1], stem) not in source.ids
                or not attested_units((t, s, pin), cuts, source.vocabulary)):
            raise ValueError(f"Cannot reconstruct the name and suffix for {t}")
        result[k] = ("state", cuts)
    return result


def observations(views, wanted):
    """Count each aligned GSD span once, retaining conflicting tokenizations."""
    a, b = views
    if not a or a.keys() != b.keys() or not all(re.fullmatch(r"zhgsd/train[0-9]+", k) for k in a):
        raise ValueError("Expected aligned GSD training sentences")
    counts = defaultdict(Counter)
    longest = max((len(t) for t, s in wanted), default=0)
    for key, sentence in a.items():
        paired = list(zip(sentence, b[key], strict=True))
        for start in range(len(paired)):
            trad, simp, ends = "", "", []
            for i in range(start, len(paired)):
                x, y = paired[i]
                if len(x[0]) != len(y[0]) or x[1] != y[1]:
                    break
                trad += x[0]
                simp += y[0]
                if len(trad) > longest:
                    break
                if (trad, simp) in wanted:
                    counts[trad, simp][tuple(ends)] += 1
                ends.append(len(trad))
    return counts


def select(source, records, views, groups):
    """Lexical evidence can block a cut. New boundaries require both GSD views."""
    multiplicity = Counter(row[:2] for row in source.rows.values())
    possible = {}
    for key, record in records.items():
        seg = record.get("segmentation")
        tags = record["pos"]["analyses"]
        if seg and not tags:
            ref = supported_reference(record, records)
            if ref and ref["form"] == "IDIOM":
                tags = [ref]
        if not seg or not tags or "UNCERTAIN" in record["pos"]["review"]:
            continue
        t, s, pin, gloss = source.rows[key]
        if (not aligned(t, s, pin) or FIXED.search(gloss) or multiplicity[t, s] != 1
                or set(groups[t]) != {t, s} or groups[s] != groups[t]):
            continue
        original = seg["rule_cuts"]
        decision = tuple(seg["cuts"])
        if original and all(item["form"] == "IDIOM" for item in tags):
            # This includes proposed cuts already vetoed by the idiom analysis.
            possible[key] = ("idiom", ())
        elif (not decision and original and t[-1] not in PLACE_SUFFIXES | {"人"}
              and all(item["tag"] in ("PROPN.NAME.PLACE", "PROPN.NAME.PERSON") for item in tags)):
            # In 馬來西亞, xi1 ya4 is internal to the name and only matches
            # 西亞 (Xi1 Ya4) after folding case. In 雷州半島, Ban4 dao3 starts
            # a named component and can stand for the common word 半島.
            syllables = pin.split()
            if any(syllables[i][0].islower()
                   and (t[i:j], s[i:j], " ".join(syllables[i:j])) not in source.ids
                   for i, j in zip(original, [*original[1:], len(t)])):
                possible[key] = ("name", ())
        elif (not original and decision and not seg["blocked"] and not record["pos"]["review"]
              and all(item["form"] != "IDIOM" for item in tags)
              and attested_units((t, s, pin), decision, source.vocabulary)):
            possible[key] = ("split", decision)
    seen = observations(views, {source.rows[k][:2] for k, (reason, _) in possible.items()
                                if reason == "split"})
    return {k: (reason, cuts) for k, (reason, cuts) in possible.items()
            if reason != "split" or set(seen.get(source.rows[k][:2], ())) == {cuts}}


def mismatches(directory, source, choices):
    """Check the actual first path separately for each available spelling."""
    examples = [(key, parts(w, cuts)) for key, (_, cuts) in choices.items()
                for w in dict.fromkeys(source.rows[key][:2])]
    if not examples:
        return set()
    predicted = analyze(directory, [g for _, g in examples])
    return {k for (k, expected), got in zip(examples, predicted, strict=True) if expected != got}


def corrections(path, source, selected, groups):
    # Exactly one target per entry, regardless of the number of written forms.
    phrases = [parts(source.rows[k][0], cuts) for k, (_, cuts) in sorted(selected.items())]
    learned, labels = learn(path, phrases, groups, COST, unigram=True)
    penalties = {}
    with (learned / "words.csv").open(encoding="utf-8", newline="") as f:
        for w, _, _, cost, label in csv.reader(f):
            if groups[w] != labels[label]:
                raise ValueError("Word changed during training")
            penalties[w] = round(FACTOR * int(cost))
    deltas = {}
    for k, (_, cuts) in selected.items():
        delta = penalties[source.rows[k][0]]
        if delta and (delta > 0) == bool(cuts):
            deltas[k] = delta
    return deltas


def rewrite(src, out, source, deltas):
    """Adjust only the target headword, preserving costs of all its components."""
    seen = defaultdict(set)
    with src.open(encoding="utf-8", newline="") as f, out.open("x", encoding="utf-8", newline="") as g:
        writer = csv.writer(g, lineterminator="\n")
        for row in csv.reader(f):
            if len(row) != 12:
                raise ValueError("Expected 12 CSV fields")
            k = source.ids.get((row[9], row[10], row[8]))
            if k in deltas:
                if row[0] not in source.rows[k][:2] or row[11] != source.rows[k][3]:
                    raise ValueError("Dictionary does not match source")
                cost = int(row[3]) + deltas[k]
                if not -32768 <= cost <= 32767:
                    raise ValueError("Unrepresentable word cost")
                row[3] = str(cost)
                seen[k].add(row[0])
            writer.writerow(row)
    if any(seen[k] != set(source.rows[k][:2]) for k in deltas):
        raise ValueError("Not all spellings received the adjustment")


def project(base, out, source, deltas):
    out.mkdir(parents=True, exist_ok=False)
    for name in FILES:
        shutil.copyfile(base / name, out / name)
    rewrite(base / "cedict.csv", out / "cedict.csv", source, deltas)
    compile_dictionary(out.parent, out.name)


def build(base, answers, gsd, simplified, out, scope="all"):
    source = Source.bundled()
    records = scoped_answers(answers, source, scope)
    groups = spellings(source.rows.values())
    choices = select(source, records, (ud(gsd), ud(simplified)), groups)
    whole, states = whole_words(source, groups), state_names(source, groups)
    if whole.keys() & states.keys():
        raise ValueError("Conflicting reviewed boundaries")
    choices.update(whole)
    choices.update(states)
    missing = mismatches(base, source, choices)
    selected = {k: pair for k, pair in choices.items() if k in missing}
    out.mkdir(parents=True, exist_ok=False)
    automatic = {k: pair for k, pair in selected.items() if k not in whole and k not in states}
    reviewed = {k: pair for k, pair in selected.items() if k in whole}
    divisions = {k: pair for k, pair in selected.items() if k in states}
    deltas = corrections(out / "training", source, automatic, groups) if automatic else {}
    learned = corrections(out / "whole", source, reviewed, groups) if reviewed else {}
    if divisions:
        learned.update(corrections(out / "states", source, divisions, groups))
    deltas.update(learned)
    boosts = iter(BOOSTS)
    trained = len(deltas)
    # Costs on overlapping entries can change one another's paths. Remove edits
    # which fail either script. If an already-correct target regresses, fail closed.
    while True:
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            candidate = Path(tmp) / "dictionary"
            project(base, candidate, source, deltas)
            bad = mismatches(candidate, source, choices)
            if bad - missing:
                raise ValueError("A previously correct short unit regressed")
            rejected = bad & deltas.keys()
            if not rejected:
                candidate.rename(out / "dictionary")
                break
            # Retry only explicit examples, e.g. a longer expression that
            # contains an already cheap idiom or place name.
            retry = rejected & learned.keys()
            if retry and (scale := next(boosts, None)):
                for k in retry:
                    deltas[k] = round(learned[k] * scale)
                continue
            for k in rejected:
                del deltas[k]
    report = {"scope": scope, "answers_sha256": sha256(answers), "source_sha256": sha256(ROOT / "cedict_ts.u8"),
              "base_sha256": {f: sha256(base / f) for f in ("cedict.csv", *FILES)},
              "training_sha256": {p.name: sha256(p) for p in (gsd, simplified)},
              "whole_sha256": sha256(WHOLE), "divisions_sha256": sha256(DIVISIONS),
              "reviewed_boosts": BOOSTS,
              "reinforced": sorted(k for k, v in learned.items() if k in deltas and deltas[k] != v),
              "cost": COST, "factor": FACTOR, "eligible": Counter(r for r, _ in choices.values()),
              "trained_entries": len(selected), "accepted": Counter(choices[k][0] for k in deltas),
              "rejected_direction": len(selected) - trained, "rejected_paths": trained - len(deltas),
              "verified_entries": len(choices) - len(bad), "remaining": sorted(bad),
              "adjusted_spellings": sum(len(set(source.rows[k][:2])) for k in deltas),
              "csv_sha256": sha256(out / "dictionary" / "cedict.csv"),
              "adjustments": {k: {"kind": choices[k][0], "cuts": choices[k][1], "delta": v}
                              for k, v in sorted(deltas.items())}}
    (out / "units.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="compiled POS and word-pair dictionary")
    parser.add_argument("answers", type=Path)
    parser.add_argument("gsd", type=Path)
    parser.add_argument("gsdsimp", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--scope", choices=["available", "all"], default="all")
    args = parser.parse_args()
    result = build(args.base, args.answers, args.gsd, args.gsdsimp, args.out, scope=args.scope)
    print(json.dumps({k: v for k, v in result.items() if k not in ("adjustments", "remaining")}, indent=2))

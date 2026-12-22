"""Verify, rebuild and package a full Qwen4 MeCab source dictionary."""

import argparse
import csv
import json
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from pos.expand import raw_answers, summarize
from pos.full import from_export
from pos.pilot import unique_fields
from pos.source import Source
from word_context import read
from .correct import project
from .evidence import complete_sentences
from .prepare import sha256
from .punctuation import supplement
from .teacher import read_rows
from .train import ROOT, candidates, compile_dictionary
from .transfer import frozen
from .units import DIVISIONS, WHOLE, mismatches, rewrite

SOURCES = ("cedict.csv", "char.def", "dicrc", "matrix.def", "pos-id.def", "unk.def")
BINARIES = ("sys.dic", "unk.dic", "char.bin", "matrix.bin")
NOTICE = """CC-CEDICT-MeCab with Qwen4 annotations
https://github.com/ueda-keisuke/CC-CEDICT-MeCab

Unzip into an empty directory. From there run
    mecab-dict-index -d . -o . -f utf-8 -t utf-8
    echo '我在北京大學學習中文。' | mecab -r /dev/null -d . -Owakati

"""
ATTRIBUTION = """Source dictionary © CC-CEDICT contributors, published by MDBG.
https://www.mdbg.net/chinese/dictionary?page=cc-cedict
Based on CEDICT © 1997, 1998 Paul Andrew Denisowski.
Adapted for MeCab with both spellings, candidate tags, short units and learned costs.
CC BY-SA 4.0 https://creativecommons.org/licenses/by-sa/4.0/

POS and word forms include machine-generated proposals. Ambiguous readings,
translations, segmentations and parts of speech can be wrong.
Model used for annotation https://huggingface.co/Qwen/Qwen4-35B-A3B
Training material and attribution https://github.com/ueda-keisuke/CC-CEDICT-MeCab/blob/master/corpus/README.md
UD Chinese GSD and GSDSimp r2.19, CC BY-SA 4.0
https://universaldependencies.org/treebanks/zh_gsd/index.html
https://universaldependencies.org/treebanks/zh_gsdsimp/index.html
Mandarin sentences by Tatoeba contributors, CC BY 2.0 FR https://tatoeba.org/en/downloads
The model weights and original training sentences are excluded from this archive.
"""
CPP_NOTICE = """
Reading costs use labeled training positions in Chinese Polyphones with Pinyin (CPP).
Kyubyong Park and Seanie Lee, g2pM, Interspeech 2020.
https://www.isca-archive.org/interspeech_2020/park20c_interspeech.html
https://github.com/kakaobrain/g2pM/tree/170526efad0a3ef9b55a9ad4579f73218f9be06c
Apache License 2.0 https://github.com/kakaobrain/g2pM/blob/170526efad0a3ef9b55a9ad4579f73218f9be06c/LICENSE
"""


def complete_answers(source, path):
    """No inferred rows. Require one saved, validated answer for every original."""
    records = {}
    for key, answer in raw_answers(path):
        if key not in source.rows:
            raise ValueError(f"Unexpected answer ID {key}")
        records[key] = from_export(source, key, answer)
    if missing := source.rows.keys() - records.keys():
        raise ValueError(f"Missing {len(missing)} answers, including {min(missing)}")
    return records


def verify_csv(directory, source, records, sentences):
    """Check every original spelling, reading, gloss and allowed POS candidate."""
    lexical, _ = candidates([], records)
    tags, punctuation = candidates(sentences, records)
    untagged = ("*",) * 4
    seen = defaultdict(set)
    symbols = set()
    counts = Counter()
    with (directory / "matrix.def").open(encoding="utf-8") as f:
        nr, nl = map(int, next(f).split())
    with (directory / "cedict.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            counts["rows"] += 1
            if len(row) != 12:
                raise ValueError(f"Expected 12 CSV fields at row {counts['rows']}")
            w = row[0]
            if (not 0 <= int(row[1]) < nl or not 0 <= int(row[2]) < nr
                    or not -32768 <= int(row[3]) <= 32767):
                raise ValueError(f"Invalid CSV layout, context or cost for {w}")
            if w in punctuation and row[4:] == ["PUNCT", "*", "*", "WORD", "*", w, w, "*"]:
                if w in symbols:
                    raise ValueError(f"Duplicate punctuation {w}")
                symbols.add(w)
                continue
            k = source.ids.get((row[9], row[10], row[8]))
            if k is None or w not in source.rows[k][:2] or row[11] != source.rows[k][3]:
                raise ValueError(f"Spelling, reading or definition changed for {w}")
            fields = tuple(row[4:8])
            if fields in seen[k, w]:
                raise ValueError(f"Duplicate candidate for {w}")
            seen[k, w].add(fields)
            counts["untagged_rows" if fields == untagged else "tagged_rows"] += 1
    if symbols != punctuation:
        raise ValueError("Punctuation coverage differs from the screened corpus")
    counts["punctuation_rows"] = len(symbols)
    for k, (t, s, _, _) in source.rows.items():
        counts["originals"] += 1
        counts["identical_spelling" if t == s else "distinct_spellings"] += 1
        counts["lexical_pos"] += int(k in lexical)
        counts["with_pos"] += int(k in tags)
        counts["multiple_candidates"] += int(len(tags.get(k, ())) > 1)
        for w in {t, s}:
            counts["spelling_rows"] += 1
            if seen.get((k, w)) != tags.get(k, {untagged}):
                raise ValueError(f"Missing or unexpected tag candidates for {k}/{w}")
    return {"csv": counts, "matrix": [nr, nl]}


def check_inputs(calibration, units, report):
    """Do not combine a calibration, a unit model and a dictionary from different runs."""
    if (calibration["scope"] != units["scope"]
            or calibration["lexical_entries"] != report["lexicon"]["coverage"]["entries"]
            or calibration["annotations_sha256"] != report["annotations_sha256"]
            or units["source_sha256"] != report["source_sha256"]
            or not calibration["answers_sha256"] == units["answers_sha256"] == report["answers_sha256"]
            or units["training_sha256"] != report["punctuation_training"]["inputs"]
            or units["whole_sha256"] != sha256(WHOLE)
            or units["divisions_sha256"] != sha256(DIVISIONS)):
        raise ValueError("Inconsistent training inputs")
    for run in calibration["training"].values():
        if (run["sentences"] != report["sentences"] or run["tokens"] != report["tokens"]
                or run["punctuation_training"] != report["punctuation_training"]):
            raise ValueError("Calibration used different sentence teachers")


def verify_training(source, directory, study, context, units_path, report, *, compact=False):
    """Replay every connection ID and word-cost adjustment after model selection."""
    selected, calibration = frozen(study, "selected")
    units = json.loads(units_path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    check_inputs(calibration, units, report)
    updates = units["adjustments"]
    deltas = {k: v["delta"] for k, v in updates.items()}
    desired = {k: (v["kind"], v["cuts"]) for k, v in updates.items()}
    if (any(k not in source.rows or type(delta) is not int or not delta for k, delta in deltas.items())
            or Counter(v["kind"] for v in updates.values()) != units["accepted"]
            or mismatches(directory, source, desired)):
        raise ValueError("Short-unit decisions do not match the compiled dictionary")
    with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
        combined = Path(tmp) / "combined"
        projected = project(selected, combined, read(context), compact=compact)
        if {k: sha256(combined / k) for k in SOURCES} != units["base_sha256"]:
            raise ValueError("Unexpected dictionary before unit training")
        updated = Path(tmp) / "cedict.csv"
        rewrite(combined / "cedict.csv", updated, source, deltas)
        if (sha256(updated) != units["csv_sha256"]
                or any(sha256(directory / k) != sha256(updated if k == "cedict.csv" else combined / k)
                       for k in SOURCES)):
            raise ValueError("Final dictionary differs from replayed training")
    return {"study_sha256": sha256(study / "report.json"), "selected": calibration["selected"],
            "context_sha256": sha256(context), "projection": projected, "unit_sha256": sha256(units_path),
            "unit_entries": len(deltas), "unit_spellings": units["adjusted_spellings"],
            "cpp_observed": calibration["cpp_observed"], "cpp_single": calibration["cpp_single"]}


def bundle(directory, out, report):
    """Compile just the sources to ensure they reproduce every binary on this host."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp)
        dest = root / "dictionary"
        dest.mkdir()
        report["source_files"] = {name: sha256(directory / name) for name in SOURCES}
        for name in SOURCES:
            (dest / name).write_bytes((directory / name).read_bytes())
        compile_dictionary(root, dest.name)
        for name in BINARIES:
            if sha256(dest / name) != sha256(directory / name):
                raise ValueError(f"Dictionary does not rebuild cleanly: {name}")
        (dest / "LICENSE").write_bytes((ROOT / "LICENSE").read_bytes())
        notice = NOTICE + ATTRIBUTION + (CPP_NOTICE if report.get("training", {}).get("cpp_observed") else "")
        (dest / "NOTICE.txt").write_text(notice, encoding="utf-8")
        (dest / "manifest.json").write_text(
            json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        with zipfile.ZipFile(out, "x") as archive:
            for name in (*SOURCES, "LICENSE", "NOTICE.txt", "manifest.json"):
                entry = zipfile.ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, (dest / name).read_bytes(), zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(out) as archive:
            for name in archive.namelist():
                if archive.read(name) != (dest / name).read_bytes():
                    raise ValueError(f"Archive verification failed for {name}")
    return sha256(out)


def package(directory, annotations, answers, out, *, punctuation_train=None, study=None, context=None,
            units=None, compact=False):
    if any((study, context, units, compact)) and not all((study, context, units, punctuation_train)):
        raise ValueError("Specify --study, --context, --units and --punctuation-train together")
    source = Source.bundled()
    records = complete_answers(source, answers)
    sentences = list(complete_sentences(read_rows(annotations), source.rows.values()))
    if not sentences:
        raise ValueError("No screened sentences")
    fragments, metadata = supplement(punctuation_train)
    report = {"source_sha256": sha256(ROOT / "cedict_ts.u8"),
              "answers_sha256": sha256(answers), "annotations_sha256": sha256(annotations),
              "sentences": len(sentences), "tokens": sum(len(r["tokens"]) for r in sentences),
              "lexicon": summarize(records), **metadata,
              **verify_csv(directory, source, records, [*sentences, *fragments])}
    if study:
        report["training"] = verify_training(source, directory, study, context, units, report, compact=compact)
    checksum = bundle(directory, out, report)
    return {**report, "archive_sha256": checksum}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dictionary", type=Path, help="compiled source directory with learned costs")
    parser.add_argument("annotations", type=Path, help="screened training annotations")
    parser.add_argument("answers", type=Path, help="full paired answers (JSONL.gz)")
    parser.add_argument("out", type=Path, help="new source zip")
    parser.add_argument("--punctuation-train", type=Path, nargs="+", help="same GSD view(s) as in the fit")
    parser.add_argument("--study", type=Path, help="replay from this frozen calibration directory")
    parser.add_argument("--context", type=Path, help="learned word-pair costs")
    parser.add_argument("--units", type=Path, help="learned units.json")
    parser.add_argument("--compact", action="store_true", help="replay context ID compaction before verification")
    args = parser.parse_args()
    print(json.dumps(package(args.dictionary, args.annotations, args.answers, args.out,
                             punctuation_train=args.punctuation_train, study=args.study,
                             context=args.context, units=args.units, compact=args.compact),
                     ensure_ascii=False, indent=2))

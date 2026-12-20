"""Export blind inputs, compare annotations or build an isolated MeCab fixture."""

import argparse
import csv
import io
import json
import shutil
from collections import Counter
from pathlib import Path

from cedict_to_csv import ENTRY, convert

from . import by_part
from .annotation import HERE, INVENTORY, entry_id, features, parse_entry, schema, system_prompt, validate


def cases():
    result = {}
    with (HERE / "pilot.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            case = json.loads(line)
            entry = parse_entry(case["source"])
            key = entry_id(entry)
            if key in result:
                raise ValueError(f"Duplicate pilot entry {key}")
            validate(entry, case["expected"])
            result[key] = case
    return result


def export(samples, directory, keyed=False):
    directory.mkdir(parents=True, exist_ok=False)
    prompt = system_prompt("by_part.md") if keyed else system_prompt()
    (directory / "system.txt").write_text(prompt, encoding="utf-8")
    if not keyed:
        (directory / "schema.json").write_text(json.dumps(schema(), indent=2) + "\n", encoding="utf-8")
    sent = 0
    with (directory / "inputs.jsonl").open("w", encoding="utf-8") as out:
        for key, case in samples.items():
            entry = parse_entry(case["source"])
            request = {"id": key, "input": entry}
            if keyed:
                plan = by_part.request(entry)
                if plan is None:
                    continue
                request["input"], request["schema"] = plan
            print(json.dumps(request, ensure_ascii=False), file=out)
            sent += 1
    return sent


def preview(samples, directory, answers=None):
    # Use the Phase 0 converter to preserve the CSV layout and both surfaces.
    if answers is None:
        answers = {k: case["expected"] for k, case in samples.items()}
    directory.mkdir(parents=True, exist_ok=False)
    by_entry = {}
    source = io.StringIO()
    print(f"#! entries={len(samples)}", file=source)
    for key, case in samples.items():
        line = case["source"]
        print(line, file=source)
        traditional, simplified, pinyin, definition = ENTRY.fullmatch(line).groups()
        by_entry[pinyin, traditional, simplified, definition] = answers[key]["analyses"]
    source.seek(0)
    base = io.StringIO()
    convert(source, base)
    base.seek(0)
    with (directory / "cedict.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        for row in csv.reader(base):
            analyses = by_entry[tuple(row[8:])]
            if not analyses:
                writer.writerow(row)  # deferred reference, keep its untagged row
            for item in analyses:
                row[4:8] = features(item["tag"], item["form"])
                writer.writerow(row)
    for name in ("char.def", "unk.def", "dicrc"):
        shutil.copyfile(HERE.parent / name, directory / name)
    (directory / "matrix.def").write_text("1 1\n0 0 0\n", encoding="utf-8")
    shutil.copyfile(HERE / "pos-id.def", directory / "pos-id.def")
    with (directory / "dicrc").open("a", encoding="utf-8") as stream:
        stream.write("\nnode-format-lex = %m\\t%h\\t%H\\n\nunk-format-lex = %m\\t%h\\t%H\\n\n"
                     "bos-format-lex =\neos-format-lex = EOS\\n\n")


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def predictions(samples, path, keyed=False):
    result = {}
    if keyed:
        for key, case in samples.items():
            entry = parse_entry(case["source"])
            if by_part.request(entry) is None:
                result[key] = by_part.normalize(entry)
    with path.open(encoding="utf-8") as stream:
        for n, line in enumerate(stream, 1):
            try:
                row = json.loads(line, object_pairs_hook=unique_fields)
                if not isinstance(row, dict) or set(row) != {"id", "answer"}:
                    raise ValueError("Expected id and answer")
                key = row["id"]
                if not isinstance(key, str) or key not in samples or key in result:
                    raise ValueError(f"Unknown or duplicate ID: {key}")
                entry = parse_entry(samples[key]["source"])
                if keyed:
                    result[key] = by_part.normalize(entry, row["answer"])
                else:
                    validate(entry, row["answer"])
                    result[key] = row["answer"]
            except ValueError as exc:
                raise ValueError(f"{path}:{n}: {exc}") from exc
    missing = samples.keys() - result.keys()
    if missing:
        raise ValueError(f"Missing {len(missing)} answers, e.g. {min(missing)}")
    return result


def labels(answer):
    candidates = {(a["tag"], a["form"]) for a in answer["analyses"]}
    evidence = {(a["tag"], a["form"], i) for a in answer["analyses"] for i in a["parts"]}
    for kind in ("notes", "unresolved"):
        evidence.update((kind, i) for i in answer[kind])
    return {
        "upos": {t.split(".")[0] for t, _ in candidates},
        "tag": {t for t, _ in candidates},
        "candidate": candidates,
        "evidence": evidence,
        "review": set(answer["review"]),
    }


def contrast_coverage(samples, answers):
    """Check that a lexical option exists. No sentence is sent to the model."""
    lookup = {}
    for key, case in samples.items():
        entry = parse_entry(case["source"])
        for word in {entry["traditional"], entry["simplified"]}:
            index = word, entry["pinyin"]
            if index in lookup:
                raise ValueError(f"Ambiguous contrast lookup: {index}")
            lookup[index] = key
    missing = []
    count = 0
    with (HERE / "contrasts.tsv").open(encoding="utf-8") as stream:
        for item in csv.DictReader(stream, delimiter="\t"):
            word = item["sentence"].split("[", 1)[1].split("]", 1)[0]
            key = lookup[word, item["pinyin"]]
            candidate = item["tag"], item["form"]
            count += 1
            if key not in answers or candidate not in labels(answers[key])["candidate"]:
                missing.append(dict(item, id=key))
    return {"retained": count - len(missing), "total": count, "missing": missing}


def compare(samples, answers):
    """Micro scores pool (entry ID, label) pairs. Ordering never matters."""
    counts = {level: Counter() for level in ("upos", "tag", "candidate", "evidence", "review")}
    differences = []
    for key, case in samples.items():
        expected, actual = labels(case["expected"]), labels(answers[key])
        changed = {}
        for level, c in counts.items():
            ref, pred = expected[level], actual[level]
            c["tp"] += len(ref & pred)
            c["fp"] += len(pred - ref)
            c["fn"] += len(ref - pred)
            c["exact"] += int(ref == pred)
            if ref != pred:
                changed[level] = {"missing": sorted(ref - pred), "extra": sorted(pred - ref)}
        if changed:
            differences.append({"id": key, "group": case["group"],
                                "headword": case["source"].split(" /")[0], "diff": changed})

    report = {}
    for level, c in counts.items():
        tp, fp, fn = c["tp"], c["fp"], c["fn"]
        report[level] = {
            "exact": c["exact"], "total": len(samples),
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        }
    return {"scores": report, "differences": differences}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["export", "preview", "score"])
    parser.add_argument("path", type=Path, help="new directory, or predictions JSONL for score")
    parser.add_argument("--by-part", action="store_true",
                        help="use a separate required output field per gloss")
    parser.add_argument("--answers", type=Path,
                        help="preview a complete prediction file instead of provisional labels")
    args = parser.parse_args()
    if args.answers is not None and args.action != "preview":
        parser.error("--answers applies only to preview")
    try:
        samples = cases()
        if args.action == "score":
            answers = predictions(samples, args.path, args.by_part)
            result = compare(samples, answers)
            result["contrasts"] = contrast_coverage(samples, answers)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.action == "export":
            sent = export(samples, args.path, args.by_part)
            print(f"{INVENTORY['version']}: {sent} requests, {len(samples) - sent} rule-only")
        else:
            if args.by_part and args.answers is None:
                parser.error("preview --by-part requires --answers")
            answers = predictions(samples, args.answers, args.by_part) if args.answers else None
            preview(samples, args.path, answers)
            print(f"{INVENTORY['version']}: {len(samples)} entries -> {args.path}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

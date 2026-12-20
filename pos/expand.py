"""Join sentence counts and one independent annotation per dictionary entry."""
import argparse
import json
from collections import Counter
from pathlib import Path

from corpus.prepare import sha256, write_rows
from corpus.teacher import read_rows
from . import bound, by_part, enrich, layered
from .annotation import as_entry
from .cache import Cache, RequestChanged, arguments, digest
from .pilot import cases, compare, contrast_coverage, unique_fields
from .reconcile import checks
from .source import Source

# Test long records, valency, geography, spelling and links in addition to the POS pilot.
EXTRA = ("研究 北京大學 土豆 睡覺 帶 垃圾 軟體 人工智能 質量 給 請 相信 參加 "
         "武漢 武漢市 青島 青島市 孫吳縣 教授 中華人民共和國 研究生 守株待兔 "
         "蒸餾 兩岸 過來 掉 解 中國人民銀行 吃飯 博士生").split()


def pilot_keys(source):
    by_head = {head: [] for head in EXTRA}
    for k, row in source.rows.items():
        if row[0] in by_head:
            by_head[row[0]].append(k)
    missing = [w for w, ids in by_head.items() if not ids]
    if missing:
        raise ValueError(f"Missing extra pilot entries: {missing}")
    return list(dict.fromkeys([*(k for ids in by_head.values() for k in ids), *cases()]))


def select(source, evidence, scope):
    if scope == "pilot":
        return pilot_keys(source)
    keys = source.rows if scope == "all" else (k for k in source.rows if k in evidence)

    def rank(key):
        item = evidence.get(key, {})
        return -sum(item.get("teacher", {}).values()), -sum(item.get("gsd_upos", {}).values()), key

    return sorted(keys, key=rank)


def observations(path):
    data = {}
    for row in read_rows(path):
        key = row.pop("id")
        if key in data:
            raise ValueError(f"Duplicate observations for {key}")
        data[key] = row
    return data


def process(source, keys, evidence, cache, method=enrich):
    records, errors, answers = {}, [], []
    for key in keys:
        item = evidence.get(key, {})
        saved = cache.original(key)
        if saved is None and cache.stats["calls"] >= cache.args.limit:
            parts = as_entry(source.rows[key])["parts"]
            if not all(by_part.fixed(g) for g in parts.values()):
                # Avoid building thousands of grammars simply to mark unsent entries.
                cache.stats["pending"] += 1
                errors.append({"id": key, "error": "pending"})
                continue
        plan = method.request(source, key, item)
        if plan is None:
            result = enrich.decode(source, key)
            cache.stats["fixed"] += 1
        else:
            data, schema = plan
            if saved:
                # Only freeze contextual hints. Any change to the entry, contract
                # or prompt still requires a distinct cache or source ID.
                if saved.get("observed") != data.pop("observed", None):
                    cache.stats["new_evidence"] += 1
                if "observed" in saved:
                    data["observed"] = saved["observed"]
                # Preserve the field order from request() for the fingerprint.
                if data.keys() == saved.keys():
                    data = {k: data[k] for k in saved}
            try:
                result, error = cache.resolve(key, data, schema, lambda x: method.decode(source, key, x))
            except RequestChanged as exc:
                cache.stats["changed_request"] += 1
                errors.append({"id": key, "error": str(exc)})
                continue
            if error:
                errors.append({"id": key, "error": error})
                continue
            answers.append({"id": key, "answer": cache.response(key)})
        records[key] = result
    return records, errors, answers


def replay(path, source, keys=None):
    """Validate raw answers. With no subset, include all rule-only records."""
    records = {}
    expected = source.rows.keys() if keys is None else set(keys)
    with path.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line, object_pairs_hook=unique_fields)
            if (not isinstance(row, dict) or set(row) != {"id", "answer"} or row["id"] not in expected
                    or row["id"] in records or row["answer"] is None):
                raise ValueError("Invalid or duplicated prediction")
            method = enrich
            if isinstance(row["answer"], dict):
                if "senses" in row["answer"]:
                    method = layered
                elif "profiles" in row["answer"]:
                    method = bound
            records[row["id"]] = method.decode(source, row["id"], row["answer"])
    for key in source.rows if keys is None else keys:
        if key not in records:
            entry = as_entry(source.rows[key])
            if not all(by_part.fixed(g) for g in entry["parts"].values()):
                if keys is None:
                    continue
                raise ValueError(f"Missing answer for {key}")
            records[key] = enrich.decode(source, key)
    return records


def join(records, evidence):
    for key, record in records.items():
        observations = evidence.get(key, {})
        yield {**record, "observations": observations, "checks": checks(record, observations),
               "linked_proposals": enrich.references(record, records)}


def summarize(records, pilot=False):
    issues, counts = Counter(), Counter()
    for r in records.values():
        counts["entries"] += 1
        counts["source_parts"] += len(r["entry"]["parts"])
        counts["pos_candidates"] += len(r["pos"]["analyses"])
        counts["unresolved_parts"] += len(r["pos"]["unresolved"])
        counts["flagged_entries"] += bool(r["pos"]["review"])
        issues.update(issue["issue"] for issue in r.get("alignment_issues", []))
        if r.get("segmentation"):
            counts["unit_decisions"] += 1
            counts["split"] += bool(r["segmentation"]["cuts"]) and not r["segmentation"]["blocked"]
            counts["rule_agreement"] += r["segmentation"]["rule_cuts"] == r["segmentation"]["cuts"]
        for item in r["generated"]:
            counts["generated_uses"] += 1
            for field in ("zh", "collocation", "example", "synonym", "antonym", "classifier", "frames"):
                counts[field] += bool(item["detail"][field])
            issues.update(item["issues"])
        counts["linked_proposals"] += len(enrich.references(r, records))
    result = {"coverage": counts, "issues": issues}
    if pilot:
        samples = cases()
        answers = {k: r["pos"] for k, r in records.items() if k in samples}
        if set(answers) == set(samples):
            result["pos_pilot"] = compare(samples, answers)["scores"]
            result["contrasts"] = contrast_coverage(samples, answers)
        else:
            result["missing_pilot_entries"] = len(samples) - len(answers)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run", help="annotate entries after aggregating training data")
    arguments(run)
    run.add_argument("evidence", type=Path)
    run.add_argument("out", type=Path)
    run.add_argument("--scope", choices=("pilot", "observed", "all"), default="pilot")
    modes = run.add_mutually_exclusive_group()
    modes.add_argument("--layered", action="store_true", help="decide short units before generating senses")
    modes.add_argument("--pos-first", action="store_true", help="bind a profile to each POS with GBNF")
    score = sub.add_parser("score", help="validate and score a complete saved pilot offline")
    score.add_argument("answers", type=Path)
    project = sub.add_parser("project", help="build a tagged MeCab seed from saved responses")
    project.add_argument("answers", type=Path)
    project.add_argument("out", type=Path)
    project.add_argument("--scope", choices=("available", "pilot", "all"), default="available",
                         help="available preserves untagged rows, pilot and all require complete answers")
    args = parser.parse_args()
    source = Source.bundled()
    if args.action == "score":
        result = summarize(replay(args.answers, source, pilot_keys(source)), pilot=True)
    elif args.action == "project":
        from corpus.train import write_seed
        keys = source.rows if args.scope == "all" else None
        if args.scope == "pilot":
            keys = pilot_keys(source)
        records = replay(args.answers, source, keys)
        args.out.mkdir(parents=True, exist_ok=False)
        counts = write_seed(args.out, source, [], records)
        result = {"entries": len(records), "csv": counts}
    else:
        evidence = observations(args.evidence)
        keys = select(source, evidence, args.scope)
        args.out.mkdir(parents=True, exist_ok=False)
        method = bound if args.pos_first else layered if args.layered else enrich
        system = method.prompt()
        with Cache(args, "lexical", system, 4096) as cache:
            records, errors, answers = process(source, keys, evidence, cache, method)
            result = {**summarize(records, args.scope == "pilot"),
                      "usage": cache.stats, "model": cache.spec["model"],
                      "scope": args.scope, "selected": len(keys), "unavailable": len(errors),
                      "config_digest": digest(cache.spec), "evidence_sha256": sha256(args.evidence)}
        write_rows(args.out / "entries.jsonl", join(records, evidence))
        write_rows(args.out / "answers.jsonl", answers)
        write_rows(args.out / "unavailable.jsonl", errors)
        flagged = Counter()
        with (args.out / "review.jsonl").open("x", encoding="utf-8") as f:
            for row in read_rows(args.out / "entries.jsonl"):
                signals = row["checks"]
                if signals or row["pos"]["review"]:
                    flagged["entries"] += 1
                    flagged.update(set(i["kind"] for i in signals))
                    item = {"id": row["id"], "word": row["entry"]["traditional"],
                            "pinyin": row["entry"]["pinyin"], "review": row["pos"]["review"],
                            "checks": signals}
                    print(json.dumps(item, ensure_ascii=False), file=f)
        result["review_queue"] = flagged
        (args.out / "report.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

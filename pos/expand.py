"""Join sentence counts and one independent annotation per dictionary entry."""
import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

from corpus.prepare import sha256, write_rows
from corpus.teacher import read_rows
from . import bound, by_part, enrich, layered, paired
from .annotation import as_entry
from .cache import Cache, RequestChanged, arguments, digest, pack
from .pilot import cases, compare, contrast_coverage, unique_fields
from .quality import count_fields, curate, screen, totals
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


def sample_keys(source):
    """A reproducible cross-section outside the hand-picked development entries."""
    excluded = set(pilot_keys(source))
    return sorted(source.rows.keys() - excluded)[:256]


def select(source, evidence, scope):
    if scope == "pilot":
        return pilot_keys(source)
    if scope == "sample":
        return sample_keys(source)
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


def scoped_answers(path, source, scope):
    """Use the same coverage contract for restoration, projection and training."""
    if scope == "available":
        return replay(path, source)
    if scope == "all":
        return replay(path, source, source.rows)
    if scope in ("pilot", "sample"):
        return replay(path, source, select(source, {}, scope))
    raise ValueError(f"Unknown answer scope: {scope}")


def raw_answers(path):
    seen = set()
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line, object_pairs_hook=unique_fields)
            if (not isinstance(row, dict) or set(row) != {"id", "answer"}
                    or not isinstance(row["id"], str) or len(row["id"]) != 24
                    or any(c not in "0123456789abcdef" for c in row["id"]) or row["id"] in seen
                    or not isinstance(row["answer"], dict)):
                raise ValueError("Invalid or duplicated prediction")
            seen.add(row["id"])
            yield row["id"], row["answer"]


def import_answers(cache, source, decode, paths):
    """Keep exported responses separate from locally issued requests.

    An export does not include the original observations, prompt or token usage.
    Never invent that provenance or overwrite an existing attempt.
    """
    db = cache.db
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS imported(
            id TEXT PRIMARY KEY, answer TEXT NOT NULL, source_sha256 TEXT NOT NULL)""")
        for path in paths:
            checksum = sha256(path)
            for key, answer in raw_answers(path):
                if key not in source.rows:
                    cache.stats["retired"] += 1
                    continue
                decode(source, key, answer)
                attempt = db.execute("SELECT finish,raw FROM attempts WHERE id=? ORDER BY attempt DESC LIMIT 1",
                                     (key,)).fetchone()
                if attempt:
                    if attempt[0] != "stop" or json.loads(attempt[1], object_pairs_hook=unique_fields) != answer:
                        raise ValueError(f"Conflicting local attempt for {key}")
                    continue
                old = db.execute("SELECT answer FROM imported WHERE id=?", (key,)).fetchone()
                if old:
                    if json.loads(old[0]) != answer:
                        raise ValueError(f"Conflicting imported answer for {key}")
                    continue
                db.execute("INSERT INTO imported VALUES (?,?,?)", (key, pack(answer), checksum))
                cache.stats["imported"] += 1
    return dict(db.execute("SELECT id,source_sha256 FROM imported"))


def process(source, keys, evidence, cache, method=enrich, *, imports=()):
    records, errors, answers = {}, [], []
    carried = import_answers(cache, source, method.decode, imports)
    for key in keys:
        if key in carried:
            raw, = cache.db.execute("SELECT answer FROM imported WHERE id=?", (key,)).fetchone()
            answer = json.loads(raw, object_pairs_hook=unique_fields)
            try:
                records[key] = method.decode(source, key, answer)
            except ValueError as exc:
                errors.append({"id": key, "error": str(exc)})
                continue
            answers.append({"id": key, "answer": answer})
            cache.stats["from_export"] += 1
            continue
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
    """Validate raw answers. Only legacy exports can omit editorial-only entries."""
    records = {}
    paired_format = False
    imported = []
    order = source.rows if keys is None else list(keys)
    expected = source.rows.keys() if keys is None else set(order)
    for key, answer in raw_answers(path):
        if key not in expected:
            raise ValueError(f"Unexpected entry {key}")
        method = (paired if "details" in answer else layered if "senses" in answer
                  else bound if "profiles" in answer else enrich)
        paired_format |= method is paired
        records[key] = method.decode(source, key, answer)
        if method is bound:
            imported.append(key)
    if paired_format:
        # Apply the same sourced corrections on both sides of a mixed export.
        # Standalone historical pilots still reproduce their original scores.
        for key in imported:
            records[key] = curate(records[key])
    for key in order:
        if key not in records:
            if paired_format:
                if keys is not None:
                    raise ValueError(f"Missing paired answer for {key}")
                continue
            entry = as_entry(source.rows[key])
            if not all(by_part.fixed(g) for g in entry["parts"].values()):
                if keys is None:
                    continue
                raise ValueError(f"Missing answer for {key}")
            records[key] = enrich.decode(source, key)
    # Legacy rule-only entries have no line in answers.jsonl. Preserve the requested
    # order, including those entries, when restoring an offline export.
    return {key: records[key] for key in order if key in records}


def with_reference(record, records):
    if not (suggestion := paired.supported_reference(record, records)):
        return record
    result = {**record, "reference_pos": suggestion}
    seg = record.get("segmentation")
    if suggestion["form"] == "IDIOM" and seg and seg["cuts"]:
        result["segmentation"] = {**seg, "blocked": True}
    return result


def join(records, evidence):
    for key, record in records.items():
        observations = evidence.get(key, {})
        record = with_reference(record, records)
        yield screen({**record, "observations": observations, "checks": checks(record, observations),
                      "linked_proposals": enrich.references(record, records)})


def summarize(records, pilot=False):
    issues, counts = Counter(), Counter()
    for record in records.values():
        r = with_reference(record, records)
        counts["entries"] += 1
        counts["source_parts"] += len(r["entry"]["parts"])
        counts["pos_candidates"] += len(r["pos"]["analyses"])
        if "reference_pos" in r:
            counts["reference_pos"] += 1
        counts["unresolved_parts"] += len(r["pos"]["unresolved"])
        if r.get("pending_uses"):
            counts["reviewed_uses_withheld"] += len(r["pending_uses"])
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


def export(out, records, evidence, result):
    flagged = Counter()
    sources = Counter()
    fields = totals()
    with (out / "entries.jsonl").open("x", encoding="utf-8") as entries, (
            out / "review.jsonl").open("x", encoding="utf-8") as review:
        for row in join(records, evidence):
            count_fields(fields, row)
            if "model_pos" in row:
                sources["editorial"] += 1
            elif row["pos"]["analyses"]:
                sources["direct"] += 1
            elif suggestion := row.get("reference_pos"):
                sources[suggestion["basis"]] += 1
            else:
                sources["missing_reference" if row["redirects"] else "missing_other"] += 1
            print(pack(row), file=entries)
            signals = row["checks"]
            if signals or row["pos"]["review"]:
                flagged["entries"] += 1
                # Count a reason once per entry, preserving first-seen order in report.json.
                flagged.update(dict.fromkeys((i["kind"] for i in signals), 1))
                item = {"id": row["id"], "word": row["entry"]["traditional"],
                        "pinyin": row["entry"]["pinyin"], "review": row["pos"]["review"],
                        "checks": signals}
                print(pack(item), file=review)
    result["review_queue"] = flagged
    result["pos_sources"] = sources
    result["generated_text"] = fields
    (out / "report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run", help="annotate entries after aggregating training data")
    arguments(run)
    run.add_argument("evidence", type=Path)
    run.add_argument("out", type=Path)
    run.add_argument("--scope", choices=("pilot", "sample", "observed", "all"), default="pilot")
    run.add_argument("--reuse-answers", type=Path, action="append", default=[],
                     help="import validated answers from this JSONL once, without re-querying those IDs")
    modes = run.add_mutually_exclusive_group()
    modes.add_argument("--layered", action="store_true", help="decide short units before generating senses")
    modes.add_argument("--pos-first", action="store_true", help="bind a profile to each POS with GBNF")
    score = sub.add_parser("score", help="validate and score a complete saved pilot offline")
    score.add_argument("answers", type=Path)
    project = sub.add_parser("project", help="build a tagged MeCab seed from saved responses")
    project.add_argument("answers", type=Path)
    project.add_argument("out", type=Path)
    project.add_argument("--scope", choices=("available", "pilot", "sample", "all"), default="available",
                         help="available preserves untagged rows, other scopes require complete answers")
    restore = sub.add_parser("restore", help="join saved answers to sources and new counts without a model")
    restore.add_argument("answers", type=Path)
    restore.add_argument("out", type=Path)
    restore.add_argument("--evidence", type=Path)
    restore.add_argument("--scope", choices=("available", "pilot", "sample", "all"), default="pilot")
    args = parser.parse_args()
    source = Source.bundled()
    if args.action == "score":
        result = summarize(replay(args.answers, source, pilot_keys(source)), pilot=True)
    elif args.action in ("project", "restore"):
        records = scoped_answers(args.answers, source, args.scope)
        args.out.mkdir(parents=True, exist_ok=False)
        if args.action == "project":
            from corpus.train import write_seed
            counts = write_seed(args.out, source, [], records, keep_connections=True)
            result = {"entries": len(records), "csv": counts}
        else:
            result = summarize(records, args.scope == "pilot")
            evidence = observations(args.evidence) if args.evidence else {}
            result["answers_sha256"] = sha256(args.answers)
            if args.evidence:
                result["evidence_sha256"] = sha256(args.evidence)
            export(args.out, records, evidence, result)
    else:
        evidence = observations(args.evidence)
        keys = select(source, evidence, args.scope)
        args.out.mkdir(parents=True, exist_ok=False)
        method = bound if args.pos_first else layered if args.layered else enrich
        system = method.prompt()
        with Cache(args, "lexical", system, 4096, initialize=bool(args.reuse_answers)) as cache:
            records, errors, answers = process(source, keys, evidence, cache, method,
                                              imports=args.reuse_answers)
            origins = dict(cache.db.execute("SELECT source_sha256,count(*) FROM imported GROUP BY source_sha256"))
            result = {**summarize(records, args.scope == "pilot"),
                      "usage": cache.stats, "model": cache.spec["model"],
                      "cache_imports": origins,
                      "scope": args.scope, "selected": len(keys), "unavailable": len(errors),
                      "config_digest": digest(cache.spec), "evidence_sha256": sha256(args.evidence)}
        write_rows(args.out / "answers.jsonl", answers)
        write_rows(args.out / "unavailable.jsonl", errors)
        export(args.out, records, evidence, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

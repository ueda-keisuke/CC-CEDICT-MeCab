"""Run one source entry per Qwen request, with durable progress and offline export."""

import argparse
import gzip
import json
import sqlite3
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from corpus.prepare import sha256
from . import bound, paired
from .annotation import as_entry
from .cache import Cache, arguments, digest, pack
from .expand import export, import_answers, observations, select, summarize
from .pilot import unique_fields
from .quality import curate
from .source import Source

TASK = "lexical-paired-v1"
MAX_TOKENS = 4096


def latest(db):
    return dict(db.execute("""SELECT id, state FROM attempts AS a WHERE attempt =
        (SELECT max(attempt) FROM attempts WHERE id = a.id)"""))


def report(cache, source):
    active = set(source.rows)
    imported = {r[0] for r in cache.db.execute("SELECT id FROM imported")}
    states = latest(cache.db)
    if imported.intersection(states):
        raise ValueError("Local and imported IDs overlap")
    counts = Counter(s for k, s in states.items() if k in active)
    counts["imported"] = len(imported & active)
    counts["pending"] = len(active - imported - states.keys())
    counts["retired"] = len((states.keys() | imported) - active)
    return {"source": len(active), "coverage": counts, "model": cache.spec["model"],
            "config_digest": digest(cache.spec)}


def source_payload(source, key, evidence, original=None):
    """Corpus counts may change after inference. Neither spelling may change."""
    data = paired.payload(source, key, evidence.get(key, {}))
    if original is not None:
        for field in set(data) | set(original):
            if field != "observed" and original.get(field) != data.get(field):
                raise ValueError(f"Stored {field} does not match {key}")
        data = original
    entry = as_entry(source.rows[key])
    parts = {**data["parts"], **data.get("check", {})}
    if (any(data.get(name) != entry[name] for name in ("traditional", "simplified", "pinyin"))
            or parts != entry["parts"] or data["parts"].keys() & data.get("check", {}).keys()):
        raise ValueError(f"Source spellings or gloss coverage changed for {key}")
    return data


def from_export(source, key, answer):
    """Allow reuse of both previous POS-first pilots and the paired export."""
    if "details" in answer:
        return paired.decode(source, key, answer)
    return curate(bound.decode(source, key, answer))


def request_grammar(data, saved_hash=None):
    """Use the current grammar for new work and only the recorded version for a replay."""
    for name, options in [("bounded", {}), ("restricted", {"limit": None}),
                          ("previous", {"legacy_text": True}), ("single", {"limit": 1})]:
        rule = paired.grammar(data, **options)
        if saved_hash is None or digest([data, rule]) == saved_hash:
            return rule, name
    raise ValueError("Request grammar or input changed")


def frozen_grammar(cache, key, data):
    row = cache.db.execute("SELECT request_hash FROM attempts WHERE id=? ORDER BY attempt DESC LIMIT 1",
                           (key,)).fetchone()
    return request_grammar(data, row[0] if row else None)[0]


def recheck(cache, source):
    """Revalidate complete failures offline, preserving the first validation error."""
    if cache.args.limit or cache.args.retry_failed:
        raise ValueError("Rechecking must run offline")
    targets = cache.db.execute("""SELECT id FROM attempts AS a WHERE state='failed' AND finish='stop'
        AND attempt = (SELECT max(attempt) FROM attempts WHERE id = a.id)""").fetchall()
    counts = Counter()
    for key, in targets:
        if key in source.rows:
            data = source_payload(source, key, {}, cache.original(key))
            record, _ = cache.resolve(key, data, frozen_grammar(cache, key, data),
                                      lambda raw: paired.decode(source, key, raw))
            counts["recovered" if record is not None else "invalid"] += 1
    return counts


def run(cache, source, evidence, args):
    """The loop assigns individual keys. Only the server's independent slots overlap."""
    if args.jobs < 1 or args.every < 1:
        raise ValueError("jobs and every must be positive")
    only_failed = getattr(args, "failures_only", False)
    if only_failed and not args.retry_failed:
        raise ValueError("--failures-only requires --retry-failed")
    cache.db.execute("PRAGMA journal_mode=WAL")
    imported = import_answers(cache, source, from_export, args.reuse_answers)
    states = latest(cache.db)
    order = select(source, evidence, "all") if args.order == "evidence" else sorted(source.rows)
    todo = [k for k in order if k not in imported and
            (k not in states or (args.retry_failed and states[k] != "done"))]
    if only_failed:
        todo = [k for k in todo if states.get(k) == "failed"]
    scheduled = todo[:args.limit]
    print(pack({**report(cache, source), "scheduled": len(scheduled), "jobs": args.jobs}), flush=True)
    if not scheduled:
        return {}
    started = time.monotonic()
    pending = iter(scheduled)
    totals = Counter()
    stop = threading.Event()
    lock = threading.Lock()

    def next_keys():
        while not stop.is_set():
            with lock:
                key = next(pending, None)
            if key is None:
                break
            yield key

    def worker():
        try:
            # Each thread has its own SQLite connection. Each RPC has its own HTTP
            # connection and no messages from previous entries.
            with Cache(args, TASK, cache.system, MAX_TOKENS) as local:
                for key in next_keys():
                    data = source_payload(source, key, evidence, local.original(key))
                    local.stats.clear()
                    record, error = local.resolve(
                        key, data, frozen_grammar(local, key, data), lambda raw: paired.decode(source, key, raw),
                        length_retry=lambda item: paired.grammar(item, limit=1))
                    with lock:
                        totals.update(local.stats)
                        totals["processed"] += 1
                        totals["valid"] += int(record is not None)
                        if error:
                            print(pack({"id": key, "error": error}), flush=True)
                        if totals["processed"] % args.every == 0 or totals["processed"] == len(scheduled):
                            elapsed = time.monotonic() - started
                            print(pack({"counts": totals, "seconds": round(elapsed, 2),
                                        "entries_per_second": round(totals["processed"] / elapsed, 4),
                                        "remaining_in_run": len(scheduled) - totals["processed"]}), flush=True)
        except BaseException:
            stop.set()
            raise

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        try:
            futures = [pool.submit(worker) for _ in range(min(args.jobs, len(scheduled)))]
            for future in futures:
                future.result()
        finally:
            stop.set()
    return dict(totals)


def validated(cache, source, evidence, counts=None):
    """Revalidate the most recent answer for each live entry in a single snapshot."""
    rows = cache.db.execute("""SELECT id, input, request_hash, raw, finish, 0 FROM attempts AS a
        WHERE attempt = (SELECT max(attempt) FROM attempts WHERE id = a.id)
        UNION ALL SELECT id, NULL, NULL, answer, 'stop', 1 FROM imported ORDER BY id""")
    for key, original, fingerprint, text, finish, imported in rows:
        if key not in source.rows or finish != "stop":
            continue
        if imported:
            answer = json.loads(text, object_pairs_hook=unique_fields)
            yield key, answer, from_export(source, key, answer)
            continue
        data = source_payload(source, key, evidence, json.loads(original))
        _, version = request_grammar(data, fingerprint)
        try:
            answer = json.loads(text, object_pairs_hook=unique_fields)
            result = paired.decode(source, key, answer)
        except ValueError:
            continue
        if counts is not None:
            # Editorial-only requests have an identical grammar in both versions.
            counts["text_grammar_" + (version if data["parts"] else "editorial")] += 1
        yield key, answer, result


def save(cache, source, evidence, out, *, partial=False):
    """Do not auto-fill references from rules. Even editorial rows need a response."""
    records, counts = {}, Counter()
    out.mkdir(parents=True, exist_ok=False)
    with cache.db:
        cache.db.execute("BEGIN")
        info = report(cache, source)
        info["cache_imports"] = dict(cache.db.execute(
            "SELECT source_sha256,count(*) FROM imported GROUP BY source_sha256"))
        for usage, in cache.db.execute("SELECT usage FROM attempts WHERE usage IS NOT NULL"):
            u = json.loads(usage)
            counts.update({k: u.get(k, 0) for k in ("prompt_tokens", "completion_tokens")})
        counts["attempts"] = cache.db.execute("SELECT count(*) FROM attempts").fetchone()[0]
        dest = out / "answers.jsonl.gz"
        with dest.open("xb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as stream:
            for key, answer, record in validated(cache, source, evidence, counts):
                if key in records:
                    raise ValueError(f"Repeated entry {key}")
                records[key] = record
                counts["paired" if "details" in answer else "previous"] += 1
                counts["same_spelling"] += int(source.rows[key][0] == source.rows[key][1])
                counts["editorial_entries"] += int("editorial" in record)
                stream.write((pack({"id": key, "answer": answer}) + "\n").encode("utf-8"))
    missing = sorted(source.rows.keys() - records.keys())
    (out / "missing.txt").write_text("".join(k + "\n" for k in missing), encoding="utf-8")
    if missing and not partial:
        raise ValueError(f"Missing {len(missing)} Qwen answers. See {out / 'missing.txt'}")
    # Match the source order used by pos.expand restore --scope all.
    records = {k: records[k] for k in source.rows if k in records}
    result = {**summarize(records), "run": info, "usage": counts, "unavailable": len(missing),
              "answers_sha256": sha256(dest), "evidence_sha256": sha256(cache.args.evidence)}
    export(out, records, evidence, result)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    job = sub.add_parser("run", help="submit only new entries to the local Unix socket")
    arguments(job)
    job.add_argument("evidence", type=Path)
    job.add_argument("--jobs", type=int, default=1, help="independent requests in flight")
    job.add_argument("--every", type=int, default=100, help="print progress after every N entries")
    job.add_argument("--order", choices=("evidence", "id"), default="evidence")
    job.add_argument("--failures-only", action="store_true",
                     help="with --retry-failed, exclude new and in-flight requests")
    job.add_argument("--reuse-answers", type=Path, action="append", default=[],
                     help="reuse a paired or POS-first export (JSONL or JSONL.gz)")
    for command in ("status", "recheck", "export"):
        read = sub.add_parser(command)
        read.add_argument("cache", type=Path)
        read.set_defaults(model=None, limit=0, retry_failed=False)
    read.add_argument("evidence", type=Path)
    read.add_argument("out", type=Path)
    read.add_argument("--partial", action="store_true", help="explicitly allow an incomplete export")
    args = cli.parse_args()
    source = Source.bundled()
    with Cache(args, TASK, paired.prompt(), MAX_TOKENS,
               initialize=bool(getattr(args, "reuse_answers", None))) as cache:
        if args.action == "status":
            result = report(cache, source)
        elif args.action == "recheck":
            counts = recheck(cache, source)
            result = {**report(cache, source), "rechecked": counts}
        else:
            evidence = observations(args.evidence)
            if args.action == "run":
                run(cache, source, evidence, args)
                result = report(cache, source)
            else:
                result = save(cache, source, evidence, args.out, partial=args.partial)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

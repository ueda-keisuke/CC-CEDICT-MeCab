"""Match exported lexical answers to actual one-entry requests, including older runs."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from corpus.prepare import sha256
from .annotation import as_entry
from .cache import digest
from .expand import raw_answers
from .full import TASK
from .paired import split_parts
from .pilot import unique_fields
from .source import Source


def check_input(row, request, task):
    original = as_entry(row)
    parts, check = split_parts(original)
    if task not in (TASK, "lexical"):
        raise ValueError("Not a lexical annotation run")
    if (not isinstance(request, dict) or any(request.get(k) != original[k]
            for k in ("traditional", "simplified", "pinyin")) or request.get("parts") != parts
            or request.get("check", {}) != (check if task == TASK else {})):
        raise ValueError("A request does not match both original spellings, reading and senses")
    return {"same_spelling": int(row[0] == row[1]), "distinct_spellings": int(row[0] != row[1]),
            "lexical_parts": len(parts), "editorial_parts_sent": len(check) if task == TASK else 0,
            "editorial_parts_preclassified": len(check) if task != TASK else 0}


def inspect(db, source, expected, seen):
    """Only real attempts count. An imported copy by itself is never proof of inference."""
    (raw_spec,), = db.execute("SELECT spec FROM config")
    spec = json.loads(raw_spec, object_pairs_hook=unique_fields)
    counts = Counter()
    rows = db.execute("""SELECT id, attempt, input, state, finish, raw, usage, error
                         FROM attempts ORDER BY id, attempt""")
    for key, attempt, payload, state, finish, raw, usage, error in rows:
        if key not in expected:
            continue
        info = check_input(source.rows[key], json.loads(payload, object_pairs_hook=unique_fields), spec["task"])
        counts["attempts"] += 1
        stats = json.loads(usage or "{}")
        for field in ("prompt_tokens", "completion_tokens"):
            value = stats.get(field)
            if type(value) is int and value > 0:
                counts[field] += value
            elif state == "done":
                raise ValueError(f"Missing token counts for {key}")
        if state != "done":
            counts["unsuccessful_attempts"] += 1
            continue
        if key in seen:
            raise ValueError(f"Duplicate completed request for {key}")
        if finish != "stop" or digest(json.loads(raw, object_pairs_hook=unique_fields)) != expected[key]:
            raise ValueError(f"Export differs from completed response for {key}")
        seen.add(key)
        counts.update(info)
        counts["verified"] += 1
        counts["retried_entries"] += int(attempt > 1)
        counts["revalidated_offline"] += int(bool(error))
    return {"config_sha256": digest(spec), "task": spec["task"], "model": spec["model"], "counts": counts}


def audit(source, answers, caches, *, partial=False):
    expected = {k: digest(answer) for k, answer in raw_answers(answers)}
    if (not expected or expected.keys() - source.rows.keys()
            or (not partial and expected.keys() != source.rows.keys())):
        raise ValueError("The export does not cover the expected source IDs")
    runs, seen, counts = [], set(), Counter()
    for path in caches:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            run = inspect(db, source, expected, seen)
        counts.update(run["counts"])
        runs.append(run)
    if missing := expected.keys() - seen:
        raise ValueError(f"No matching original request for {len(missing)} entries including {min(missing)}")
    return {"source_entries": len(source.rows), "answers_sha256": sha256(answers),
            "complete": len(seen) == len(source.rows), "totals": counts, "runs": runs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("answers", type=Path, help="exported JSONL or JSONL.gz")
    parser.add_argument("caches", nargs="+", type=Path, help="all databases that made the original calls")
    parser.add_argument("--partial", action="store_true", help="inspect only the IDs in an in-progress export")
    args = parser.parse_args()
    report = audit(Source.bundled(), args.answers, args.caches, partial=args.partial)
    print(json.dumps(report, indent=2))

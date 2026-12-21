"""List just the paired entries needing a new call, then check reuse after a refresh."""

import argparse
import gzip
import json
from pathlib import Path

from cedict_to_csv import read_entries
from corpus.prepare import sha256
from .cache import digest
from .expand import raw_answers
from .source import Source


def read_source(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        return Source(read_entries(stream))


def describe(key, row):
    traditional, simplified, pinyin, _ = row
    return dict(id=key, traditional=traditional, simplified=simplified, pinyin=pinyin)


def plan(old, new):
    """Pair a gloss revision only on an exact match of both forms and the reading."""
    added, revised, removed = [], [], []
    for key, row in new.rows.items():
        if key in old.rows:
            if old.rows[key] != row:
                raise ValueError(f"Source ID collision for {key}")
            continue
        item = describe(key, row)
        if prior := old.ids.get(row[:3]):
            revised.append({**item, "previous_id": prior})
        else:
            added.append(item)
    for key, row in old.rows.items():
        if row[:3] not in new.ids:
            removed.append(describe(key, row))
    needed = len(added) + len(revised)
    return dict(previous_entries=len(old.rows), entries=len(new.rows),
                unchanged=len(new.rows) - needed, needs_answer=needed,
                added=added, revised=revised, removed=removed)


def compare(before, after, answers=None):
    old, new = read_source(before), read_source(after)
    result = dict(previous_source_sha256=sha256(before), source_sha256=sha256(after), **plan(old, new))
    if answers is None:
        return result
    previous, current = answers
    stored = {key: digest(answer) for key, answer in raw_answers(previous)}
    if stored.keys() != old.rows.keys():
        raise ValueError("Previous answers do not cover the previous dictionary")
    count = reused = 0
    for key, answer in raw_answers(current):
        if key not in new.rows:
            raise ValueError(f"Stale or foreign answer for {key}")
        if key in stored:
            if digest(answer) != stored[key]:
                raise ValueError(f"Changed answer for unchanged entry {key}")
            reused += 1
        count += 1
    if count != len(new.rows) or reused != result["unchanged"]:
        raise ValueError("Incomplete answers for updated dictionary")
    result.update(previous_answers_sha256=sha256(previous), answers_sha256=sha256(current),
                  identical_answers=reused)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before", type=Path, help="previous CC-CEDICT v1 export (.u8 or .gz)")
    cli.add_argument("after", type=Path, help="updated CC-CEDICT v1 export (.u8 or .gz)")
    cli.add_argument("--answers", type=Path, nargs=2, metavar=("OLD", "NEW"),
                     help="also require complete exports and verify unchanged responses")
    args = cli.parse_args()
    print(json.dumps(compare(args.before, args.after, args.answers), indent=2, ensure_ascii=False))

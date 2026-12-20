"""Check coverage of illustrative verb frames; the examples are never model input."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from .annotation import HERE
from .enrich import FRAMES
from .expand import pilot_keys, replay
from .source import Source


def score(records):
    index = {(r["entry"]["traditional"], r["entry"]["pinyin"]): r for r in records.values()}
    counts, found, missing = Counter(), Counter(), []
    with (HERE / "frames.tsv").open(encoding="utf-8") as f:
        for check in csv.DictReader(f, delimiter="\t"):
            word, pin = check["traditional"], check["pinyin"]
            record = index[word, pin]
            part, expected = check["part"], check["required"]
            if (part not in record["entry"]["parts"] or expected not in FRAMES
                    or word not in check["example"]):
                raise ValueError(f"Invalid check: {check}")
            predicted = {frame for candidate in record["generated"]
                         if candidate["part"] == int(part) and candidate["tag"] == "VERB.MAIN"
                         for frame in candidate["detail"]["frames"]}
            counts[expected] += 1
            if expected in predicted:
                found[expected] += 1
            else:
                missing.append({**check, "predicted": sorted(predicted)})
    return {"checks": sum(counts.values()), "found": sum(found.values()),
            "by_frame": {k: [found[k], n] for k, n in counts.items()}, "missing": missing}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("answers", type=Path)
    args = p.parse_args()
    source = Source.bundled()
    print(json.dumps(score(replay(args.answers, source, pilot_keys(source))), ensure_ascii=False, indent=2))

"""Look up paired Qwen4 annotations by either spelling, without a model or server."""

import argparse
from collections import defaultdict
from pathlib import Path

from .annotation import HERE
from .cache import pack
from .expand import join, observations, raw_answers
from .full import from_export
from .paired import label
from .source import Source

DEFAULT = HERE / "results/paired.jsonl.gz"


def lookup(source, answers, words, pinyin=None, *, evidence=None):
    """Keep all requested readings, deduplicating only identical source IDs."""
    wanted = set(words)
    hits = defaultdict(list)
    for key, (trad, simp, pin, _) in source.rows.items():
        if pinyin is None or pin == pinyin:
            for w in {trad, simp} & wanted:
                hits[w].append(key)
    if absent := wanted - hits.keys():
        raise ValueError(f"No matching source reading for {', '.join(sorted(absent))}")
    order = dict.fromkeys(key for w in words for key in hits[w])
    keys = set(order)
    for key in order:
        for link in source.redirects(key).values():
            if link["state"] == "linked":
                keys.add(link["path"][-1])
    records = {}
    for key, answer in raw_answers(answers):
        if key in keys:
            records[key] = from_export(source, key, answer)
    if missing := order.keys() - records.keys():
        raise ValueError(f"Missing answers for {len(missing)} matching source entries")
    annotated = {r["id"]: r for r in join(records, evidence or {})}
    return [annotated[k] for k in order]


def display(row):
    entry = row["entry"]
    print(f'{entry["traditional"]} | {entry["simplified"]} [{entry["pinyin"]}]')
    for field, name in (("gsd_upos", "UD GSD"), ("teacher", "Qwen4 · corpus")):
        if counts := row.get("observations", {}).get(field):
            print(f"  {name} · " + " · ".join(f"{tag} × {counts[tag]}" for tag in sorted(counts)))
    for n, gloss in entry["parts"].items():
        print(f"  {n}. {gloss}")
        if note := row.get("usage_notes", {}).get(n):
            print(f'     編註 · {note["note"]} ({note["source"]})')
        uses = [u for u in row["generated"] if u["part"] == int(n)]
        if not uses:
            explicit = [a for a in row["pos"]["analyses"] if int(n) in a["parts"]]
            ref = row.get("reference_pos", {})
            if ref.get("part") == int(n) or int(n) in ref.get("parts", ()):
                explicit.append(ref)
            for a in explicit:
                print("     " + label(a["tag"], a["form"]))
        for u in uses:
            d = u["detail"]
            codes = [label(u["tag"], u["form"]), d["semantic"], *d["frames"], *d["usage"]]
            if d["domain"] != "GENERAL":
                codes.append(d["domain"])
            print("     Qwen4 · " + " · ".join(codes))
            if text := "  ".join(s for s in (d["zh"], d["example"], d["collocation"]) if s):
                print("     " + text)
            related = [name + " " + d[k] for k, name in (
                ("synonym", "近义词"), ("antonym", "反义词"), ("classifier", "量词")) if d[k]]
            if related:
                print("     " + " · ".join(related))
    if seg := row.get("segmentation"):
        if not seg["blocked"]:
            print("  Qwen4 → " + " | ".join(dict.fromkeys([seg["traditional"], seg["simplified"]])))
    flags = set(row["pos"]["review"]) | {check["kind"] for check in row["checks"]}
    if flags:
        print("  ⚑ " + ", ".join(sorted(flags)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("words", nargs="+")
    parser.add_argument("--pinyin", help="exact tone-number spelling, case sensitive")
    parser.add_argument("--answers", type=Path, default=DEFAULT)
    parser.add_argument("--evidence", type=Path, help="per-entry corpus counts for the same source release")
    parser.add_argument("--json", action="store_true", help="emit one full JSON object per entry")
    args = parser.parse_args()
    try:
        data = observations(args.evidence) if args.evidence else {}
        rows = lookup(Source.bundled(), args.answers, args.words, args.pinyin, evidence=data)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    for row in rows:
        if args.json:
            print(pack(row))
        else:
            display(row)

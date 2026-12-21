"""Mine short place-name boundaries confirmed by CC-CEDICT and the paired Qwen answers."""

import argparse
import json
from collections import Counter
from pathlib import Path

from pos.annotation import HERE
from pos.expand import scoped_answers
from pos.paired import PLACE_ENDINGS
from pos.segments import analyze
from pos.source import Source
from short_units import aligned, attested_units
from .correct import DATA, load, spellings
from .prepare import script_tools, sha256


def select(source, records, groups, family, excluded):
    """Require a competing tail, e.g. 山區 in 倉山區, and an explicit reverse link."""
    seen = set(excluded)
    counts = Counter(row[:2] for row in source.rows.values())
    for key, (t, s, pin, _) in source.rows.items():
        if (len(t) < 3 or not aligned(t, s, pin) or not pin[0].isupper()
                or (t[-1], s[-1], pin.split()[-1]) not in PLACE_ENDINGS
                or counts[t, s] != 1 or key not in records):
            continue
        record = records[key]
        seg = record.get("segmentation")
        cuts = [len(t) - 1]
        if (not seg or seg["blocked"] or seg["cuts"] != cuts or seg["rule_cuts"] != cuts
                or record["pos"]["review"] or record.get("pending_uses")
                or {item["tag"] for item in record["pos"]["analyses"]} != {"PROPN.NAME.PLACE"}
                or not attested_units((t, s, pin), cuts, source.vocabulary)):
            continue
        root = source.ids.get((t[:-1], s[:-1], pin.rsplit(" ", 1)[0]))
        if not root or not any(link["state"] == "linked" and link["path"] == [key]
                               for link in source.redirects(root).values()):
            continue
        if not any(t[i:] in groups or s[i:] in groups for i in range(1, len(t) - 1)):
            continue
        if any(set(groups[a]) != {a, b} or groups[a] != groups[b]
               for a, b in [(t[:-1], s[:-1]), (t[-1], s[-1])]):
            continue
        identity = family(t)
        if identity == family(s) and identity not in seen:
            seen.add(identity)
            yield key


def examples(source, keys):
    for key in keys:
        for w in dict.fromkeys(source.rows[key][:2]):
            yield [w[:-1], w[-1]]


def prepare(answers, output, scope, dictionary=None):
    source = Source.bundled()
    records = scoped_answers(answers, source, scope)
    groups = spellings(source.rows.values())
    _, family = script_tools(source.rows.values())
    other = [HERE / "short.txt", *(f for f in DATA.glob("*.txt") if f.name != "places.txt")]
    exclude = {family("".join(words)) for f in other for words in load(f)}
    keys = list(select(source, records, groups, family, exclude))
    if not keys:
        raise ValueError("No confirmed place names with competing boundaries")
    # The CRF shares an identity between reciprocal forms. Count each pair once.
    with output.open("x", encoding="utf-8") as f:
        for k in keys:
            word = source.rows[k][0]
            print(word[:-1], word[-1], file=f)
    both = list(examples(source, keys))
    report = {"examples": len(keys), "spellings": len(both), "sha256": sha256(output)}
    if dictionary:
        got = analyze(dictionary, both)
        report["misses"] = [w for w, guess in zip(both, got, strict=True) if w != guess]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("answers", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--scope", choices=["available", "all"], default="all")
    parser.add_argument("--check", type=Path, help="also test both spellings against this MeCab dictionary")
    args = parser.parse_args()
    print(json.dumps(prepare(args.answers, args.out, args.scope, args.check), ensure_ascii=False))

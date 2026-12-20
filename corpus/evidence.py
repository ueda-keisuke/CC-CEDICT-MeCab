"""Count independent uses before enriching a CC-CEDICT entry.

Store raw corpus material separately. Use GSD and GSDSimp jointly to identify
the spelling pair; an aligned token contributes at most one observation.
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from pos.annotation import as_entry, entry_id, features
from pos.cache import pack
from .prepare import entries, sha256, ud, write_rows
from .teacher import read_rows


def complete_sentences(rows, source):
    """Allow only complete training families with references to this snapshot."""
    known = {r[:3]: entry_id(as_entry(r)) for r in source}
    seen, ids = set(), set()
    for r in rows:
        if r["split"] == "diagnostic":
            continue
        if r["split"] != "train" or not r.get("attribution"):
            raise ValueError("Expected an attributed training row")
        if not r.get("family") or r["family"] in seen or r["id"] in ids:
            raise ValueError("Non-independent training sentences")
        seen.add(r["family"])
        ids.add(r["id"])
        if r["issues"]:
            continue
        start = 0
        for t in r["tokens"]:
            w = t["w"]
            if (not w or t["start"] != start or not r["text"].startswith(w, start)
                    or "issue" in t or any(c.isspace() or c == "," for c in w)):
                raise ValueError("Training sentence has invalid boundaries")
            start += len(w)
            features(t["tag"], t["form"])
            key = (t["traditional"], t["simplified"], t["pinyin"])
            if t["tag"] == "PUNCT":
                if key != (w, w, "*") or "entry" in t:
                    raise ValueError("Unexpected punctuation data")
            elif w not in key[:2] or key not in known or known[key] != t.get("entry"):
                raise ValueError(f"Changed reading or dictionary source for {w}")
        if not start or start != len(r["text"]):
            raise ValueError("Training sentence is incomplete")
        yield r


def syntax(words):
    """Read dependents from one UD tree. No object is not proof of intransitivity."""
    complements = defaultdict(set)
    classifiers = defaultdict(list)
    for token in words:
        head, dep = int(token[4]), token[5]
        if not 0 <= head <= len(words):
            raise ValueError("Invalid UD head")
        if not head:
            continue
        if dep in ("obj", "iobj", "xcomp", "ccomp"):
            complements[head].add(dep)
        if dep == "clf":
            number = words[head - 1]
            if number[5] in ("nummod", "det") and int(number[4]):
                classifiers[int(number[4])].append(token[0])
    return complements, classifiers


def count(source, sentences, a, b):
    if a.keys() != b.keys() or not all(key.startswith("zhgsd/train") for key in a):
        raise ValueError("Expected aligned GSD training families")
    pairs = defaultdict(list)
    for row in source:
        pairs[row[:2]].append(row)
    counts = defaultdict(lambda: defaultdict(Counter))
    stats = Counter()
    for name, words in a.items():
        other = b[name]
        if len(words) != len(other):
            stats["skipped_families"] += 1
            continue
        complements, classifiers = syntax(words)
        for index, (left, right) in enumerate(zip(words, other), 1):
            candidates = pairs.get((left[0], right[0]), ())
            if len(candidates) != 1 or left[1] != right[1]:
                stats["unassigned_gsd"] += 1
                continue
            key = entry_id(as_entry(candidates[0]))
            counts[key]["gsd_upos"][left[1]] += 1
            if left[1] == "VERB" and complements[index]:
                counts[key]["gsd_complements"]["+".join(sorted(complements[index]))] += 1
            if classifiers[index]:
                counts[key]["gsd_classifiers"].update(classifiers[index])
            stats["assigned_gsd"] += 1
    for row in complete_sentences(sentences, source):
        tokens = row["tokens"]
        for i, t in enumerate(tokens):
            if "entry" not in t:
                continue
            item = counts[t["entry"]]
            item["teacher"][t["tag"] + ":" + t["form"]] += 1
            item["surfaces"][t["w"]] += 1
            item["previous"][tokens[i-1]["tag"] if i else "BOS"] += 1
            item["next"][tokens[i+1]["tag"] if i+1 < len(tokens) else "EOS"] += 1
            stats["assigned_teacher"] += 1
    stats["entries_with_evidence"] = len(counts)
    stats["entries_with_teacher"] = sum("teacher" in item for item in counts.values())
    return [{"id": k, **counts[k]} for k in sorted(counts)], stats


def hints(evidence):
    # Only weak, repeated observations are sent to the model. Never feed back
    # generated usages as dictionary evidence or force an unobserved sense out.
    return {source: {k: n for k, n in sorted(evidence[source].items()) if n >= 2}
            for source in ("gsd_upos", "teacher", "gsd_complements", "gsd_classifiers")
            if max(evidence.get(source, {}).values(), default=0) >= 2}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("gsd", type=Path)
    p.add_argument("gsdsimp", type=Path)
    p.add_argument("annotations", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    rows, stats = count(entries(), read_rows(args.annotations), ud(args.gsd), ud(args.gsdsimp))
    write_rows(args.out, rows)
    print(pack({"counts": stats, "sha256": sha256(args.out)}))

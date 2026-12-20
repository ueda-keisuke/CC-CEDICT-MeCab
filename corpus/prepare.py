"""Prepare attributed sentence families before annotating dictionary entries."""
import argparse
import bz2
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from cedict_to_csv import read_entries
from pos.annotation import HERE
from pos.cache import digest, pack


def entries():
    with (HERE.parent / "cedict_ts.u8").open(encoding="utf-8") as stream:
        return read_entries(stream)


def ud(path):
    """Keep the two GSD views aligned by source ID and token position."""
    sentences = {}
    for paragraph in path.read_text(encoding="utf-8").strip().split("\n\n"):
        headers, tokens = {}, []
        for line in paragraph.splitlines():
            if line.startswith("# "):
                key, _, value = line[2:].partition(" = ")
                headers[key] = value
                continue
            f = line.split("\t")
            if f[0].isdigit():
                if int(f[0]) != len(tokens) + 1 or len(f) != 10:
                    raise ValueError("Expected consecutive integer IDs and ten CoNLL-U fields")
                misc = dict(m.split("=", 1) for m in f[9].split("|") if "=" in m)
                tokens.append((f[1], f[3], f[4], misc.get("Translit", ""), f[6], f[7]))
        key = headers["parallel_id"]
        if key in sentences or not tokens:
            raise ValueError(f"Invalid sentence {key}")
        sentences[key] = tokens
    return sentences


def pair_stats(original, converted, source):
    if original.keys() != converted.keys():
        raise ValueError("UD sentence families differ")
    mapping = defaultdict(set)
    for trad, simp, pin, _ in source:
        mapping[trad, simp].add(pin)
    stats = Counter()
    for key, tokens in original.items():
        other = converted[key]
        stats["families"] += 1
        if len(tokens) != len(other):
            stats["different_length"] += 1
            continue
        changed = False
        for a, b in zip(tokens, other):
            stats["tokens"] += 1
            stats["upos_disagreements"] += a[1] != b[1]
            if a[0] != b[0]:
                changed = True
                stats["changed_tokens"] += 1
                n = len(mapping.get((a[0], b[0]), ()))
                status = "unique" if n == 1 else "multiple" if n else "no_pair"
                stats[status] += 1
        stats["changed_sentences"] += changed
    return dict(stats)


def script_tools(source, paired=None):
    # Restrict hints to explicit single-character mappings. Component IDs below
    # are for partitioning only. They are never used to change the text.
    edges = defaultdict(set)
    trad, simp = set(), set()
    for a, b, _, _ in source:
        if len(a) == len(b) == 1:
            trad.add(a)
            simp.add(b)
            if a != b:
                edges[a].add(b)
                edges[b].add(a)
    if paired is not None:
        # A simplified character such as 年 can also be an ordinary traditional
        # character. Exclude shared forms observed in the aligned training data.
        trad, simp = [set("".join(t[0] for words in view.values() for t in words))
                      for view in paired]
        for key, sentence in paired[0].items():
            other = paired[1][key]
            if len(sentence) != len(other):
                continue
            for a, b in zip(sentence, other):
                if len(a[0]) == len(b[0]):
                    for x, y in zip(a[0], b[0]):
                        if x != y:
                            edges[x].add(y)
                            edges[y].add(x)
    groups = {}
    for c in edges:
        if c in groups:
            continue
        todo, found = [c], set()
        while todo:
            x = todo.pop()
            if x not in found:
                found.add(x)
                todo.extend(edges[x])
        groups.update(dict.fromkeys(found, min(found)))
    mapping = str.maketrans(groups)
    trad_only, simp_only = trad - simp, simp - trad

    def identify(text):
        t = not trad_only.isdisjoint(text)
        s = not simp_only.isdisjoint(text)
        return ("mixed" if s else "hant") if t else ("hans" if s else "shared")

    def family(text):
        # Punctuation changes and parallel scripts stay on the same side.
        return digest("".join(x for x in text.translate(mapping) if x.isalnum()))
    return identify, family


def select(path, source, blocked, per_script, holdout, paired=None):
    identify, family = script_tools(source, paired)
    exclude = {family(text) for text in blocked}
    counts = Counter()
    pool = {}
    with bz2.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            number, lang, text, author, _, _ = line.rstrip("\n").split("\t")
            counts["input"] += 1
            if lang != "cmn" or not author or author == r"\N" or not number.isdigit():
                continue
            if not re.fullmatch(r"[\u3400-\u9fff，、；：]{5,21}[。！？]", text):
                continue
            script = identify(text)
            if script == "mixed":
                counts["mixed"] += 1
                continue
            group = family(text)
            if group in exclude:
                counts["blocked"] += 1
                continue
            data = {"id": "tatoeba:" + number, "text": text, "script": script, "family": group,
                    "attribution": {"author": author, "license": "CC BY 2.0 FR",
                                    "url": "https://tatoeba.org/en/sentences/show/" + number}}
            if group not in pool or int(number) < int(pool[group]["id"].split(":")[1]):
                pool[group] = data
    counts["eligible_families"] = len(pool)
    selected = []
    for group in sorted(pool):
        item = pool[group]
        split = "holdout" if int(group[:8], 16) % 5 == 0 else "train"
        column = split + "_" + item["script"]
        if counts[column] < (holdout if split == "holdout" else per_script):
            counts[column] += 1
            selected.append({**item, "split": split})
    if len(selected) != 3 * (per_script + holdout):
        raise ValueError(f"Insufficient samples: {counts}")
    return selected, dict(counts)


def write_rows(path, rows):
    with path.open("x", encoding="utf-8") as out:
        for row in rows:
            print(pack(row), file=out)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gsd", type=Path)
    parser.add_argument("gsdsimp", type=Path)
    parser.add_argument("tatoeba", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--per-script", type=int, default=100)
    parser.add_argument("--holdout", type=int, default=20)
    parser.add_argument("--exclude-ud", type=Path, action="append", default=[],
                        help="exclude these additional CoNLL-U sentences from the sample")
    args = parser.parse_args()
    if args.per_script <= 0 or args.holdout < 0:
        parser.error("require --per-script > 0, --holdout >= 0")
    source = entries()
    a, b = ud(args.gsd), ud(args.gsdsimp)
    if not all(k.startswith("zhgsd/train") for k in a):
        parser.error("use only GSD training files")
    paired = pair_stats(a, b, source)
    excluded = ["".join(t[0] for t in tokens) for tokens in a.values()]
    for path in args.exclude_ud:
        excluded.extend("".join(t[0] for t in tokens) for tokens in ud(path).values())
    excluded.extend(line.split("\t")[0].replace("[", "").replace("]", "")
                    for line in (HERE / "contrasts.tsv").read_text(encoding="utf-8").splitlines()[1:])
    excluded.extend(line.replace(" ", "") for line in (HERE / "short.txt").read_text(
        encoding="utf-8").splitlines())
    selected, sampling = select(args.tatoeba, source, excluded, args.per_script, args.holdout, (a, b))
    args.out.mkdir(parents=True, exist_ok=False)
    for split in ("train", "holdout"):
        write_rows(args.out / (split + ".jsonl"), (r for r in selected if r["split"] == split))
    inputs = (args.gsd, args.gsdsimp, args.tatoeba, *args.exclude_ud)
    stats = {"source_sha256": {p.name: sha256(p) for p in inputs},
             "paired": paired, "tatoeba": sampling}
    (args.out / "sources.json").write_text(pack(stats) + "\n", encoding="utf-8")
    print(json.dumps(stats, indent=2))

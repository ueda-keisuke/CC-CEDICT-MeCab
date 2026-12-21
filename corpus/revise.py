"""Apply reviewed, occurrence-specific corrections to a copy of the screened teachers."""
import argparse
import csv
import json
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from pos.annotation import features
from pos.source import Source
from .evidence import complete_sentences
from .prepare import script_tools, sha256, ud, write_rows
from .teacher import mecab_line, read_rows

PATCH = Path(__file__).parent / "corrections" / "labels.tsv"


def label(token):
    form = token["form"]
    tag = token["tag"] + ("/" + form if form != "WORD" else "")
    return "|".join((token["traditional"], token["simplified"], token["pinyin"], tag))


def load(path):
    """The same edit can be shared by several explicitly listed occurrences."""
    changes = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        if next(rows, []) != ["locations", "before", "after"]:
            raise ValueError("Expected locations, before and after")
        for locations, before, after in rows:
            if not locations or not before or not after or before == after:
                raise ValueError("Empty or redundant correction")
            for loc in locations.split():
                key, offset = loc.rsplit("@", 1)
                start = int(offset)
                if start < 0 or not key or start in changes[key]:
                    raise ValueError(f"Invalid or repeated token location {loc}")
                changes[key][start] = (before.split(" + "), after)
    if not changes:
        raise ValueError("No corrections")
    return changes


def replacements(text, start, target, source):
    """Recover the exact original surface while allowing a boundary to move."""
    result = []
    for spec in target.split(" + "):
        a, b, pin, pos = spec.split("|")
        tag, _, form = pos.partition("/")
        form = form or "WORD"
        features(tag, form)
        entry = source.ids.get((a, b, pin))
        choices = {s for s in (a, b) if s and text.startswith(s)}
        if not entry or len(choices) != 1 or tag == "PUNCT":
            raise ValueError(f"Invalid replacement at {start}: {spec}")
        w, = choices
        token = dict(w=w, start=start, traditional=a, simplified=b, pinyin=pin,
                     entry=entry, tag=tag, form=form)
        if label(token) != spec or (len(w) == 1 and form in {"IDIOM", "PHRASE", "SEP"}):
            raise ValueError("Noncanonical replacement")
        result.append(token)
        start += len(w)
        text = text[len(w):]
    if text:
        raise ValueError("Replacement does not cover the old span")
    return result


def revise(sentences, changes, source):
    """Never rewrite the text or generalize an edit to a different context."""
    result, counts = [], Counter()
    used = set()
    for row in sentences:
        key, tokens = row["id"], row["tokens"]
        edits = changes.get(key, {})
        if not edits:
            result.append(row)
            continue
        if key in used or row["split"] != "train" or row["issues"]:
            raise ValueError(f"Expected one screened training sentence for {key}")
        used.add(key)
        new, applied = [], set()
        i = 0
        while i < len(tokens):
            t = tokens[i]
            start = t["start"]
            if start not in edits:
                new.append(t)
                i += 1
                continue
            old, target = edits[start]
            span = tokens[i:i + len(old)]
            if [label(x) for x in span] != old or any("entry" not in x for x in span):
                raise ValueError(f"Unexpected original label at {key}@{start}")
            updated = replacements("".join(x["w"] for x in span), start, target, source)
            if len(updated) > 1:
                counts["split" if len(span) == 1 else "resegmented"] += 1
            elif len(span) > 1:
                counts["joined"] += 1
            else:
                token, = updated
                counts["reading"] += t["pinyin"] != token["pinyin"]
                counts["pair"] += any(t[x] != token[x] for x in ("traditional", "simplified"))
                counts["tag"] += t["tag"] != token["tag"]
                counts["form"] += t["form"] != token["form"]
            counts["edits"] += 1
            new.extend(updated)
            i += len(span)
            applied.add(start)
        if applied != edits.keys():
            raise ValueError(f"Missing or overlapping edits for {key}")
        result.append({**row, "tokens": new})
    if unknown := changes.keys() - used:
        raise ValueError(f"Missing reviewed sentence {min(unknown)}")
    counts["changed_sentences"] = len(used)
    return result, counts


def examples(path, source, views):
    """Import authored MeCab sentences, checking both spellings and each reading."""
    if len(views) != 2 or not views[0] or views[0].keys() != views[1].keys() or not all(
            k.startswith("zhgsd/train") for k in views[0]):
        raise ValueError("Expected parallel GSD training views")
    script, family = script_tools(source.rows.values(), views)
    rows, tokens, text = [], [], ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line == "EOS":
            if not tokens or not any("entry" in t for t in tokens):
                raise ValueError("Empty training example")
            rows.append(dict(id=f"local:{family(text)}", text=text, script=script(text),
                             family=family(text), attribution={"file": path.name},
                             split="train", tokens=tokens, issues=[]))
            tokens, text = [], ""
            continue
        w, fields = line.split("\t")
        a, b, c, form, pin, trad, simp, _ = fields.split(",")
        tag = ".".join(v for v in (a, b, c) if v != "*")
        token = dict(w=w, start=len(text), traditional=trad, simplified=simp, pinyin=pin,
                     tag=tag, form=form)
        if tag == "PUNCT":
            if len(w) != 1 or not unicodedata.category(w).startswith("P") or form != "WORD":
                raise ValueError(f"Invalid punctuation in {line}")
        else:
            key = source.ids.get((trad, simp, pin))
            if not key or w not in (trad, simp) or (len(w) == 1 and form in {"IDIOM", "PHRASE", "SEP"}):
                raise ValueError(f"Invalid word or reading in {line}")
            token["entry"] = key
        if mecab_line(token) != line:
            raise ValueError(f"Noncanonical MeCab fields in {line}")
        tokens.append(token)
        text += w
    if tokens or not rows:
        raise ValueError("Expected complete sentences ending with EOS")
    return list(complete_sentences(rows, source.rows.values()))


def build(annotations, out, patch=PATCH, *, add=None, train_views=None):
    source = Source.bundled()
    rows = list(complete_sentences(read_rows(annotations), source.rows.values()))
    corrected, stats = revise(rows, load(patch), source)
    if bool(add) != bool(train_views):
        raise ValueError("Additional sentences require both GSD training views")
    extra = {}
    if add:
        authored = examples(add, source, tuple(map(ud, train_views)))
        extra = {"examples_sha256": sha256(add), "added_sentences": len(authored),
                 "added_tokens": sum(len(r["tokens"]) for r in authored),
                 "train_views": {p.name: sha256(p) for p in train_views}}
        corrected.extend(authored)
    verified = list(complete_sentences(corrected, source.rows.values()))
    out.mkdir(parents=True, exist_ok=False)
    dest = out / "annotations.jsonl"
    write_rows(dest, verified)
    report = {"input_sha256": sha256(annotations), "patch_sha256": sha256(patch),
              "annotations_sha256": sha256(dest), "sentences": len(verified),
              "tokens_before": sum(len(r["tokens"]) for r in rows),
              "tokens_after": sum(len(r["tokens"]) for r in verified), **stats, **extra}
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--patch", type=Path, default=PATCH)
    parser.add_argument("--add", type=Path, help="additional annotated training sentences in MeCab format")
    parser.add_argument("--train-views", type=Path, nargs=2, metavar=("GSD", "GSDSIMP"))
    args = parser.parse_args()
    print(json.dumps(build(args.annotations, args.out, args.patch,
                           add=args.add, train_views=args.train_views), indent=2))

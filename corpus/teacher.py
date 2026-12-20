"""Annotate one training family at a time, preserving the original writing system."""

import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path

from pos.annotation import HERE, INVENTORY, allowed_forms, as_entry, entry_id, features, system_prompt
from pos.cache import Cache, arguments, pack
from short_units import unit_plan
from .grammar import GUIDE, lattice
from .prepare import entries, write_rows


def enum(values):
    return {"type": "string", "enum": list(values)}


def record(**fields):
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


def labels():
    result = {}
    for tag in INVENTORY["tags"]:
        for form in allowed_forms(tag):
            if form == "WORD":
                result[tag] = (tag, form)
            elif (form in ("SEP", "PREFIX", "SUFFIX") or tag in ("X.MORPH", "X.FIXED")
                  or form == "BOUND" and tag.startswith("DET.")
                  or form == "IDIOM" and tag.startswith(("VERB.MAIN", "NOUN.COMMON", "ADJ.", "ADV."))):
                result[tag + ":" + form] = (tag, form)
    return result


TAGS = labels()


class Lexicon:
    def __init__(self, source):
        self.lookup = defaultdict(list)
        self.cuts, _ = unit_plan(source)
        for row in source:
            for w in dict.fromkeys(row[:2]):
                self.lookup[w].append(row)
        self.longest = max(map(len, self.lookup))

    def options(self, word):
        rows = self.lookup.get(word, ())
        if len(rows) < 2:
            return {"": rows[0]} if rows else {}
        counts = Counter(r[2] for r in rows)
        return {p if counts[p] == 1 else f"{p}|{t}|{s}": (t, s, p, g)
                for t, s, p, g in rows}

    def request(self, text):
        readings, short = {}, {}
        for i in range(len(text)):
            for n in range(1, min(len(text) - i, self.longest) + 1):
                w = text[i:i+n]
                options = self.options(w)
                if len(options) > 1:
                    readings[w] = list(options)
                for row in options.values():
                    if row[:3] in self.cuts:
                        cuts = self.cuts[row[:3]]
                        short[w] = " ".join(w[a:b] for a, b in zip((0, *cuts), (*cuts, n)))
        choices = dict.fromkeys(["", "?", *(v for options in readings.values() for v in options)])
        word = record(w={"type": "string"}, t=enum(TAGS), r=enum(choices))
        return ({"text": text, "readings": readings, "short": list(short.values())},
                record(words={"type": "array", "items": word, "minItems": 1}))

    def decode(self, text, answer):
        if not isinstance(answer, dict) or set(answer) != {"words"} or not isinstance(answer["words"], list):
            raise ValueError("Expected a words array")
        tokens = []
        start = 0
        for item in answer["words"]:
            if (not isinstance(item, dict) or set(item) != {"w", "t", "r"}
                    or not all(isinstance(v, str) for v in item.values())
                    or not item["w"] or item["t"] not in TAGS):
                raise ValueError("Invalid token")
            w, reading = item["w"], item["r"]
            if not text.startswith(w, start) or any(c.isspace() for c in w):
                raise ValueError(f"Surface mismatch at {start}")
            tag, form = TAGS[item["t"]]
            token = {"w": w, "start": start, "tag": tag, "form": form}
            options = self.options(w)
            if any(unicodedata.category(c).startswith("P") for c in w) or tag == "PUNCT":
                if len(w) != 1 or not unicodedata.category(w).startswith("P") or tag != "PUNCT" or reading:
                    raise ValueError("Punctuation must be a single PUNCT token with no reading")
                token.update(pinyin="*", traditional=w, simplified=w)
            elif not options:
                token.update(issue="oov")
            elif reading not in options:
                token.update(issue="unresolved" if reading in ("", "?") else "wrong_choice",
                             choices=list(options))
            else:
                row = options[reading]
                token.update(pinyin=row[2], traditional=row[0], simplified=row[1],
                             entry=entry_id(as_entry(row)))
                if len(w) == 1 and form in ("IDIOM", "SEP", "PHRASE"):
                    token["issue"] = "impossible_form"
            tokens.append(token)
            start += len(w)
        if start != len(text) or not tokens:
            raise ValueError("Sentence incomplete")
        return tokens


def contrasts():
    rows = (HERE / "contrasts.tsv").read_text(encoding="utf-8").splitlines()[1:]
    for n, line in enumerate(rows, 1):
        sentence, pin, tag, form = line.split("\t")
        left, w, right = re.split(r"[\[\]]", sentence)
        yield {"id": f"contrast:{n}", "split": "diagnostic", "text": left + w + right,
               "expected": {"start": len(left), "w": w, "pinyin": pin, "tag": tag, "form": form}}


def annotate(rows, cache, lex, *, constrained=False, previous=None):
    seen, seen_ids = set(), set()
    for row in rows:
        if row["split"] == "train":
            if not row.get("attribution") or not row.get("family") or row["family"] in seen:
                raise ValueError("Missing attribution or duplicate family")
            seen.add(row["family"])
        elif row["split"] != "diagnostic":
            raise ValueError("Only training or diagnostic records are allowed")
        if row["id"] in seen_ids:
            raise ValueError("Duplicate sentence ID")
        seen_ids.add(row["id"])
        text = row["text"]
        data, contract = lex.request(text)

        def decode(answer):
            return lex.decode(text, answer)

        if previous is not None and row["split"] == "train":
            saved, _ = previous.resolve(row["id"], data, contract, decode)
            if saved and not any("issue" in t for t in saved):
                yield {**row, "tokens": saved, "issues": [], "method": "schema"}
                continue
        if constrained:
            contract = lattice(text, lex, TAGS)
        tokens, error = cache.resolve(row["id"], data, contract, decode)
        issues = sorted({t["issue"] for t in tokens or [] if "issue" in t})
        if error:
            issues.append(error)
        yield {**row, "tokens": tokens or [], "issues": issues,
               "method": "grammar" if constrained else "schema"}


def mecab_line(t):
    return t["w"] + "\t" + ",".join((*features(t["tag"], t["form"]), t["pinyin"],
                                    t["traditional"], t["simplified"], "*"))


def write_corpus(path, rows):
    with path.open("x", encoding="utf-8") as out:
        for row in rows:
            if row["split"] != "train" or row["issues"] or not row["tokens"]:
                raise ValueError("Only complete training sentences are exportable")
            for t in row["tokens"]:
                print(mecab_line(t), file=out)
            print("EOS", file=out)


def report(rows):
    stats, issues, scripts, scores = Counter(), Counter(), Counter(), Counter()
    for row in rows:
        tokens = row["tokens"]
        if row["split"] == "diagnostic":
            exp = row["expected"]
            scores["total"] += 1
            for t in tokens:
                if (t["start"], t["w"]) == (exp["start"], exp["w"]):
                    scores["boundaries"] += 1
                    for k in ("tag", "form", "pinyin"):
                        scores[k] += exp[k] == t.get(k)
                    scores["all"] += all(t.get(k) == v for k, v in exp.items())
            continue
        stats["sentences"] += 1
        stats["segmented"] += bool(tokens)
        stats["tokens"] += len(tokens)
        if not row["issues"]:
            stats["complete"] += 1
            stats["complete_tokens"] += len(tokens)
            scripts[row["script"]] += 1
        for t in tokens:
            if "issue" in t:
                issues[t["issue"]] += 1
    return dict(training=stats, token_issues=issues, complete_by_script=scripts, diagnostic=scores)


def read_rows(path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    arguments(p)
    p.add_argument("train", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--contrasts", action="store_true")
    p.add_argument("--grammar", action="store_true", help="constrain the output to paths through the text")
    p.add_argument("--reuse-ok", type=Path, help="reuse complete training rows from a schema cache")
    args = p.parse_args()
    if args.reuse_ok and not args.grammar:
        p.error("--reuse-ok requires --grammar")
    args.out.mkdir(exist_ok=False, parents=True)
    lex = Lexicon(entries())
    system = system_prompt(Path(__file__).with_suffix(".md").resolve())
    inputs = list(read_rows(args.train))
    if not all(r["split"] == "train" for r in inputs):
        p.error("Expected a training file")
    if args.contrasts:
        inputs.extend(contrasts())
    with ExitStack() as stack:
        previous = None
        if args.reuse_ok:
            old = argparse.Namespace(cache=args.reuse_ok, limit=0, retry_failed=False, model=args.model)
            previous = stack.enter_context(Cache(old, "corpus", system, 1024))
        cache = stack.enter_context(Cache(args, "corpus", system + GUIDE if args.grammar else system, 1024))
        if previous and previous.spec["model"] != cache.spec["model"]:
            p.error("Cannot mix two teacher models")
        rows = list(annotate(inputs, cache, lex, constrained=args.grammar, previous=previous))
        stats = {**report(rows), "usage": cache.stats, "model": cache.spec["model"]}
        if previous:
            stats["retained_training"] = sum(r["method"] == "schema" for r in rows)
    write_rows(args.out / "annotations.jsonl", rows)
    write_corpus(args.out / "train.txt", (r for r in rows if not r["issues"] and r["split"] == "train"))
    (args.out / "report.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, indent=2))

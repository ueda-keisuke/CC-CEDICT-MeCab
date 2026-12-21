"""Build contiguous GSD training runs with a unique existing MeCab label per word."""

import re
from collections import Counter, defaultdict

from pos.annotation import features
from .prepare import script_tools, ud


def choices(source, tags):
    """Use both spellings and UPOS. Neither a guessed reading nor UD transliteration is allowed."""
    options = defaultdict(set)
    for key, labels in tags.items():
        traditional, simplified, pinyin, _ = source.rows[key]
        for fields in labels:
            tag = ".".join(x for x in fields[:3] if x != "*")
            if features(tag, fields[3]) != fields:
                raise ValueError("Unexpected lexical feature layout")
            options[traditional, simplified, fields[0]].add((key, pinyin, tag, fields[3]))
    return options


def fragments(views, options, punctuation, family, used=()):
    a, b = views
    if not a or a.keys() != b.keys() or not all(re.fullmatch(r"zhgsd/train[0-9]+", k) for k in a):
        raise ValueError("Expected both aligned GSD training views")
    rows, seen = [], set(used)
    counts, numbers = Counter(), Counter()
    for name, sentence in a.items():
        other = b[name]
        if len(sentence) != len(other):
            raise ValueError(f"Unaligned tokens for {name}")
        keys = {family("".join(t[0] for t in words)) for words in (sentence, other)}
        if not keys.isdisjoint(seen):
            counts["excluded_families"] += 1
            continue
        seen.update(keys)
        counts["families"] += 1
        run = []

        def flush():
            if sum(t["tag"] != "PUNCT" for t in run) >= 2:
                rows.append({"source": name, "tokens": run.copy(), "split": "train", "issues": []})
                counts["fragments"] += 1
                counts["tokens"] += len(run)
            run.clear()

        for left, right in zip(sentence, other, strict=True):
            t, upos = left[:2]
            s = right[0]
            counts["positions"] += 1
            if upos != right[1]:
                counts["disagreement"] += 1
                flush()
                continue
            if t == s and re.fullmatch(r"[0-9０-９]+", t):
                numbers[upos] += 1
            if upos == "PUNCT" and t in punctuation and s in punctuation:
                token = {"w": t, "tag": "PUNCT", "form": "WORD", "pinyin": "*",
                         "traditional": t, "simplified": t}
            else:
                candidates = options.get((t, s, upos), ())
                if len(candidates) != 1:
                    counts["ambiguous" if candidates else "missing"] += 1
                    flush()
                    continue
                (key, pinyin, tag, form), = candidates
                token = {"w": t, "tag": tag, "form": form, "pinyin": pinyin, "entry": key,
                         "traditional": t, "simplified": s}
            run.append(token)
            counts["matched"] += 1
        flush()
    return rows, {"aligned": counts, "digit_upos": numbers}


def align(paths, source, sentences, tags, punctuation):
    if not paths or len(paths) != 2:
        raise ValueError("Pass the GSD and GSDSimp train files in that order")
    views = tuple(ud(p) for p in paths)
    _, family = script_tools(source.rows.values(), views)
    used = {family(r["text"]) for r in sentences}
    extra, stats = fragments(views, choices(source, tags), punctuation, family, used)
    if not extra:
        raise ValueError("No uniquely labeled GSD runs")
    return extra, stats

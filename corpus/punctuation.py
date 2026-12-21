"""Prepare deduplicated punctuation boundaries from the GSD training split."""

import re
import unicodedata
from collections import Counter

from .prepare import sha256, ud


def prefer_known_marks(path):
    """Skip the grouped unknown candidate when the seed has a SYMBOL match."""
    data = path.read_text(encoding="utf-8")
    updated, count = re.subn(r"^(SYMBOL[ \t]+)1(?=[ \t]+1[ \t]+0\b)", r"\g<1>0",
                             data, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Expected one SYMBOL 1 1 0 category")
    path.write_text(updated, encoding="utf-8")


def patterns(sentences):
    """Keep non-ASCII punctuation seen twice, including observed two-mark runs."""
    counts = Counter()
    for key, tokens in sentences.items():
        if not re.fullmatch(r"zhgsd/train[0-9]+", key):
            raise ValueError(f"Expected GSD training sentences, got {key}")
        previous = ""
        for word, upos, *_ in tokens:
            if (upos != "PUNCT" or len(word) != 1 or word.isascii()
                    or not unicodedata.category(word).startswith("P")):
                previous = ""
                continue
            counts[word] += 1
            if previous:
                counts[previous + word] += 1
            previous = word
    pairs = {s for s, n in counts.items() if len(s) == 2 and n >= 2}
    represented = set("".join(pairs))
    singles = {s for s, n in counts.items() if len(s) == 1 and n >= 2 and s not in represented}
    return sorted(singles | pairs)


def supplement(paths):
    """Return auxiliary training fragments separately from the sentence teachers."""
    if paths is None:
        return [], {}
    if not paths or len(paths) > 2 or len({p.name for p in paths}) != len(paths):
        raise ValueError("Expected one or two distinct GSD training views")
    views = [ud(p) for p in paths]
    if len(views) == 2:
        first, second = views
        if first.keys() != second.keys() or any(len(first[k]) != len(second[k]) for k in first):
            raise ValueError("Mismatched GSD training views")
        # The published views disagree on a few SYM vs PUNCT tags. Skip
        # the disputed position in both views, keeping it as a separator.
        for key, left in first.items():
            right = second[key]
            for i, (a, b) in enumerate(zip(left, right, strict=True)):
                if (a[1] == "PUNCT") != (b[1] == "PUNCT"):
                    left[i] = right[i] = ("", "_")
    # Two written forms of one training example never supply two votes.
    units = sorted({text for view in views for text in patterns(view)})
    if not units:
        raise ValueError("No frequent training punctuation")
    rows = []
    for text in units:
        tokens = [{"w": w, "start": i, "tag": "PUNCT", "form": "WORD", "pinyin": "*",
                   "traditional": w, "simplified": w} for i, w in enumerate(text)]
        rows.append({"text": text, "tokens": tokens, "split": "train", "issues": [],
                     "source": "gsd-train-punctuation"})
    return rows, {"punctuation_training": {"inputs": {p.name: sha256(p) for p in paths},
                                          "fragments": len(rows),
                                          "tokens": sum(map(len, units)), "patterns": units}}

"""Prefer independently attested short units while preserving every MeCab row."""

import re
from collections import Counter, defaultdict


# Use both spellings and tone numbers. Capitals often change inside a name.
def index_key(traditional, simplified, pinyin):
    return traditional, simplified, pinyin.casefold()


def vocabulary_for(keys):
    words = set()
    for key in keys:
        words.add(key)
        words.add(index_key(*key))
    return words


FIXED = re.compile(r"\b(?:idiom|proverb|saying|loanword|transliteration|onomatopoeia)\b|\((?:onom\.|name)\)")
HAN = re.compile(r"[\u3400-\u9fff]+")
# A single trailing character needs stronger evidence than a multi-character word.
PLACE_SUFFIXES = frozenset("市省縣區鎮鄉村")
SUFFIXES = PLACE_SUFFIXES | frozenset("站店廠館校院局部隊團會者員師家性化式型類法業費卡票書網節課度")
PREFIXES = frozenset("不未非最各每第")


def aligned(trad, simp, pinyin):
    return (len(trad) == len(simp) == len(pinyin.split())
            and HAN.fullmatch(trad) is not None and HAN.fullmatch(simp) is not None)


def reading_ranks(entries, observed=None):
    """Break single-character ties without changing a surface's best cost.

    Count exact (traditional, simplified, syllable) triples in longer entries.
    Preserve case so an ordinary reading does not count as a surname. Corpus
    counts, if supplied by an experiment, refer to the observed spelling only.
    """
    observed = observed or {}
    support = Counter()
    options = defaultdict(list)
    for trad, simp, pinyin, _ in entries:
        if not aligned(trad, simp, pinyin):
            continue
        if len(trad) == 1:
            for surface in {trad, simp}:
                options[surface].append((trad, simp, pinyin))
        else:
            support.update(zip(trad, simp, pinyin.split()))

    for surface, candidates in options.items():
        if len(candidates) < 2:
            continue
        counts = observed.get(surface, {})
        ranked = sorted(((counts.get(k[2].casefold(), 0), support[k]), k)
                        for k in candidates)
        score = ranked[-1][0]
        if score > ranked[-2][0] and max(score) >= 2:
            yield surface, ranked


def reading_preferences(entries, observed=None):
    return {w: ranks[-1][1] for w, ranks in reading_ranks(entries, observed)}


def attested_units(key, cuts, vocabulary):
    """Check a lossless, order-preserving partition against the whole dictionary."""
    trad, simp, pinyin = key
    if not aligned(*key) or not cuts or any(type(i) is not int for i in cuts):
        return False
    syllables = pinyin.split()
    start = 0
    multi = False
    for end in [*cuts, len(trad)]:
        if not start < end <= len(trad):
            return False
        piece = index_key(trad[start:end], simp[start:end], " ".join(syllables[start:end]))
        if piece not in vocabulary:
            return False
        multi |= end - start > 1
        start = end
    return multi


def boundaries(key, definition, vocabulary):
    """Find a full path of attested components, favoring short words."""
    trad, simp, pinyin = key
    n = len(trad)
    if n < 3 or not aligned(*key) or FIXED.search(definition):
        return ()
    proper = pinyin[0].isupper()
    syllables = pinyin.split()
    # A path can contain several lexical bases, e.g. 中華 / 人民 / 共和國.
    # Allow a single-character affix only at an edge.
    paths = {0: ()}
    for end in range(1, n + 1):
        for start in range(end):
            if start not in paths or (start == 0 and end == n):
                continue
            if end - start == 1:
                prefix = end == 1 and not proper and trad[0] in PREFIXES
                suffix = end == n and trad[-1] in (PLACE_SUFFIXES | {"人"} if proper else SUFFIXES)
                if not (prefix or suffix):
                    continue
            elif start and proper and not syllables[start][0].isupper():
                # Avoid reinterpreting the middle of a transliterated name.
                if (trad[:start], simp[:start], " ".join(syllables[:start])) not in vocabulary:
                    continue
            piece = index_key(trad[start:end], simp[start:end], " ".join(syllables[start:end]))
            if piece not in vocabulary:
                continue
            path = paths[start] + (end,)
            if len(path) > len(paths.get(end, ())):
                paths[end] = path
    return paths.get(n, ())[:-1]


def unit_plan(entries, overrides=None):
    """Choose candidate partitions. Never emit components not in this snapshot."""
    vocabulary = vocabulary_for(entry[:3] for entry in entries)
    selected, support = {}, Counter()
    for trad, simp, pinyin, definition in entries:
        key = trad, simp, pinyin
        cuts = boundaries(key, definition, vocabulary)
        if overrides and key in overrides and not FIXED.search(definition):
            proposal = overrides[key]
            if not proposal or attested_units(key, proposal, vocabulary):
                cuts = tuple(proposal)
        if not cuts:
            continue
        selected[key] = cuts
        start = 0
        for end in cuts + (len(trad),):
            if end - start >= 2:
                support.update({trad[start:end], simp[start:end]})
            start = end
    return selected, support


def word_cost(key, definition, selected):
    """Scores use the original scale. Lower total cost wins in MeCab."""
    n = len(key[0])
    original = max(-32768, int(-400 * n ** 1.5))
    if selected is None or n < 3 or FIXED.search(definition):
        return original
    if key in selected:
        # Every permitted partition includes a multi-character component,
        # whose cost beats this linear score. Keep the long node for -a.
        return max(-32768, -400 * n)
    # A lexical three-character word beats 2+1 alone, but 3+1 loses to 2+2.
    return -1740 if n == 3 and aligned(*key) else original

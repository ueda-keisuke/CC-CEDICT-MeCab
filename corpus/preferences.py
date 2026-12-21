"""Learn homograph preferences without generating new spellings, readings or tags."""

import csv
import math
import re
from collections import Counter, defaultdict

from pos.annotation import INVENTORY, features
from .correct import DATA, extend, spellings
from .polyphones import blocks, nodes
from .prepare import sha256, ud

CUES = DATA / "readings.tsv"
UPOS = {tag.split(".")[0] for tag in INVENTORY["tags"]}
BORDER = "#"


def cue_rows(path=CUES):
    """A bracketed word has one target analysis and up to two adjacent observations."""
    seen = set()
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter="\t")
        if next(reader, None) != ["sentence", "pinyin", "tag", "previous", "next"]:
            raise ValueError("Expected contextual reading examples")
        for sentence, pin, tag, previous, following in reader:
            match = re.fullmatch(r"([^\[\]]*)\[([^\[\]]+)\]([^\[\]]*)", sentence)
            if not match or not pin or previous == following == "-":
                raise ValueError(f"Missing target or neighbors in {sentence}")
            prefix, word, suffix = match.groups()
            text = prefix + word + suffix
            if text in seen:
                raise ValueError("Duplicate training sentence")
            seen.add(text)
            sides = []
            for item, adjacent in [(previous, prefix.endswith), (following, suffix.startswith)]:
                if item == "-":
                    sides.append(None)
                    continue
                surface, _, label = item.rpartition("/")
                if not surface or not adjacent(surface) or label not in UPOS | {"CLF"}:
                    raise ValueError(f"Invalid neighbor {item} in {sentence}")
                sides.append(label)
            yield text, len(prefix), word, (*features(tag, "WORD"), pin), tuple(sides)


def cpp_neighbors(directory, examples):
    """Keep the annotated reading. Use the decoder only for boundaries and neighboring POS."""
    for start in range(0, len(examples), 2048):
        batch = examples[start:start + 2048]
        for (text, i, label), analysis in zip(batch, blocks(directory, batch), strict=True):
            tokens = [(a, b, fields.split(",", 1)[0]) for a, b, fields in nodes(text, analysis)]
            for j, (a, b, _) in enumerate(tokens):
                if a <= i < b:
                    if b == a + 1:
                        prev = tokens[j-1][2] if j else BORDER
                        nxt = tokens[j+1][2] if j + 1 < len(tokens) else BORDER
                        yield text[i], label, (prev, nxt)
                    break
            else:
                raise ValueError("Missing marked position in the CPP training text")


def key_of(groups, word):
    return groups.get(word, (word,))[0]


def majorities(paths, groups, options):
    """Count a GSD position once, requiring unambiguous script mapping and matching UPOS."""
    a, b = map(ud, paths)
    if (not a or a.keys() != b.keys()
            or not all(re.fullmatch(r"zhgsd/train\d+", key) for key in a)):
        raise ValueError("Expected aligned GSD train files")
    counts = defaultdict(Counter)
    for k, sentence in a.items():
        for left, right in zip(sentence, b[k], strict=True):
            w, label = left[:2]
            key = key_of(groups, w)
            if (label == right[1] and right[0] in groups.get(w, (w,))
                    and len(options.get(key, ())) > 1 and label in options[key]):
                counts[key][label] += 1
    costs = {}
    for key, values in counts.items():
        best = max(values.values())
        if best < 2 or best < .95 * sum(values.values()):
            continue
        for label in options[key] - {"*"}:
            delta = min(6, round(2 * math.log((best + 1) / (values[label] + 1))))
            if delta:
                costs[key, label] = delta
    return costs


def preferences(observations, options, *, marked):
    """Learn a cost vector for each side of each competing analysis."""
    counts = defaultdict(Counter)
    for word, label, neighbors in observations:
        if label not in options.get(word, ()):
            if not marked:
                raise ValueError(f"No matching dictionary candidate for {word}: {label}")
            continue
        if len(options[word]) > 1:
            counts[word][label, *neighbors] += 1
    costs = defaultdict(lambda: [{}, {}])
    for word, events in counts.items():
        seen = {label for label, _, _ in events}
        if marked and len(seen) < 2:
            continue
        sides = defaultdict(Counter)
        for (label, left, right), n in events.items():
            for i, neighbor in enumerate((left, right)):
                if neighbor not in ("*", "UNK", None):
                    sides[i, neighbor][label] += n
        for (i, neighbor), freq in sides.items():
            if marked and sum(freq.values()) < 2:
                continue
            best = math.log1p(max(freq.values()))
            for label in options[word]:
                if marked:
                    # CPP has no POS annotation. Preserve the prior between options
                    # unobserved here and the least frequent observed reading.
                    n = freq[label] if label in seen else min(freq[x] for x in seen)
                    value = min(18, round(6 * (best - math.log1p(n))))
                else:
                    value = round(16 * (best / 2 - math.log1p(freq[label])))
                if value:
                    side = costs[word, label][i]
                    side[neighbor] = value
                    if marked and neighbor == "NOUN":
                        side["CLF"] = value
    return costs


def classes(path):
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        number, fields = line.split(" ", 1)
        cat = "CLF" if fields.startswith("NOUN,CLF,") else fields.split(",", 1)[0]
        if number == "0" and cat == "BOS/EOS":
            cat = BORDER
        if int(number) in result or cat not in UPOS | {"CLF", "*", "UNK", BORDER}:
            raise ValueError("Expected one coarse category per MeCab context ID")
        result[int(number)] = cat
    if result.get(0) != BORDER or result.keys() != set(range(len(result))):
        raise ValueError("Missing context ID or sentence boundary")
    return result


def fit(directory, out, source, paths, cpp, cues=CUES):
    groups = spellings(source.rows.values())
    upos, readings, labels = (defaultdict(set) for _ in range(3))
    with (directory / "cedict.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            word = key_of(groups, row[0])
            upos[word].add(row[4])
            if len(word) == 1:
                readings[word].add(row[8].casefold())
            labels[word].add(tuple(row[4:9]))
    prior = majorities(paths, groups, upos)
    single = [(key_of(groups, w), pin, neighbors) for w, pin, neighbors in cpp_neighbors(directory, cpp)]
    marked = preferences(single, readings, marked=True)
    authored = [(key_of(groups, w), label, neighbors) for _, _, w, label, neighbors in cue_rows(cues)]
    corrections = preferences(authored, labels, marked=False)
    left, right = (classes(directory / name) for name in ("left-id.def", "right-id.def"))

    def context(row):
        word = key_of(groups, row[0])
        before, after = Counter(), Counter()
        for table, key in [(marked, row[8].casefold()), (corrections, tuple(row[4:9]))]:
            if offsets := table.get((word, key)):
                before.update(offsets[0])
                after.update(offsets[1])
        return (tuple(sorted(before.items())) or None, tuple(sorted(after.items())) or None,
                prior.get((word, row[4]), 0))

    def transition(r, prev, l, nxt):
        # The previous token selects by its successor's left ID, and vice versa.
        return (dict(prev or ()).get(left[l], 0) + dict(nxt or ()).get(right[r], 0))

    stats = extend(directory, out, context, transition)
    return {**stats, "single": len(single), "examples": len(authored), "example_sha256": sha256(cues),
            "gsd_upos_costs": len(prior), "cpp_reading_contexts": len(marked),
            "manual_contexts": len(corrections)}

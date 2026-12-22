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
FORMS = DATA / "forms.tsv"
FORM_DEV = DATA / "forms-dev.tsv"
UPOS = {tag.split(".")[0] for tag in INVENTORY["tags"]}
BORDER = "#"


def cue_rows(path=CUES, *, spelling=False, probe=False):
    """A bracketed word has one target analysis and up to two adjacent observations."""
    seen = set()
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter="\t")
        header = ["sentence", "pinyin", "traditional" if spelling else "tag"]
        if not probe:
            header.extend(("previous", "next"))
        if next(reader, None) != header:
            raise ValueError("Expected contextual reading examples")
        for fields in reader:
            sentence, pin, target, previous, following = fields + (["-", "-"] if probe else [])
            match = re.fullmatch(r"([^\[\]]*)\[([^\[\]]+)\]([^\[\]]*)", sentence)
            if not match or not pin or not target or (not probe and previous == following == "-"):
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
                if not surface or not adjacent(surface) or label not in UPOS | {"CLF", "LEX"}:
                    raise ValueError(f"Invalid neighbor {item} in {sentence}")
                sides.append("=" + surface if label == "LEX" else label)
            label = (target, word, pin) if spelling else (*features(target, "WORD"), pin)
            yield text, len(prefix), word, label, tuple(sides)


def cue_texts():
    for path, spelling, probe in [(CUES, False, False), (FORMS, True, False), (FORM_DEV, True, True)]:
        for text, *_ in cue_rows(path, spelling=spelling, probe=probe):
            yield text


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
            counts[word][(label, *neighbors)] += 1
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


def cue_features(cues, groups, *, spelling=False):
    """LEX singles out an adjacent word, sharing only reciprocal spellings."""
    for _, _, word, label, neighbors in cue_rows(cues, spelling=spelling):
        keys = []
        for value in neighbors:
            if value and value.startswith("="):
                if value[1:] not in groups:
                    raise ValueError(f"No dictionary neighbor for {value[1:]}")
                value = "=" + key_of(groups, value[1:])
            keys.append(value)
        yield word if spelling else key_of(groups, word), label, tuple(keys)


def context_side(costs, identity):
    return (tuple(sorted(costs.items())), identity) if costs or identity else None


def neighbor_cost(state, other, category):
    if not state:
        return 0
    costs = dict(state[0])
    # An observed lexical cue replaces its broad category, never doubling it.
    return costs.get(other[1] if other else None, costs.get(category, 0))


def fit(directory, out, source, paths, cpp, cues=CUES, forms=FORMS):
    groups = spellings(source.rows.values())
    paired = list(cue_features(forms, groups, spelling=True))
    surface_forms = {w: set() for w, _, _ in paired}
    upos, readings, labels = (defaultdict(set) for _ in range(3))
    with (directory / "cedict.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            word = key_of(groups, row[0])
            upos[word].add(row[4])
            if len(word) == 1:
                readings[word].add(row[8].casefold())
            labels[word].add(tuple(row[4:9]))
            if row[0] in surface_forms:
                surface_forms[row[0]].add((row[9], row[10], row[8]))
    prior = majorities(paths, groups, upos)
    single = [(key_of(groups, w), pin, neighbors) for w, pin, neighbors in cpp_neighbors(directory, cpp)]
    marked = preferences(single, readings, marked=True)
    authored = list(cue_features(cues, groups))
    corrections = preferences(authored, labels, marked=False)
    # Same POS and pinyin can still denote different originals, e.g. 麵 and 面.
    # Only adjust entries reached through the observed input spelling.
    form_costs = preferences(paired, surface_forms, marked=False)
    cue_words = [{k[i] for _, _, k in authored + paired if k[i] and k[i].startswith("=")} for i in (0, 1)]
    left, right = (classes(directory / name) for name in ("left-id.def", "right-id.def"))

    def context(row):
        word = key_of(groups, row[0])
        before, after = Counter(), Counter()
        for table, surface, key in [(marked, word, row[8].casefold()),
                                    (corrections, word, tuple(row[4:9])),
                                    (form_costs, row[0], (row[9], row[10], row[8]))]:
            if offsets := table.get((surface, key)):
                before.update(offsets[0])
                after.update(offsets[1])
        identity = "=" + word
        return (context_side(before, identity if identity in cue_words[1] else None),
                context_side(after, identity if identity in cue_words[0] else None),
                prior.get((word, row[4]), 0))

    def transition(r, prev, l, nxt):
        # The previous token selects by its successor's left ID, and vice versa.
        return neighbor_cost(prev, nxt, left[l]) + neighbor_cost(nxt, prev, right[r])

    stats = extend(directory, out, context, transition)
    return {**stats, "single": len(single), "examples": len(authored), "example_sha256": sha256(cues),
            "form_examples": len(paired), "form_sha256": sha256(forms), "form_contexts": len(form_costs),
            "gsd_upos_costs": len(prior), "cpp_reading_contexts": len(marked),
            "manual_contexts": len(corrections), "lexical_neighbors": len(set.union(*cue_words))}

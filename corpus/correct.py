"""Train MeCab word-pair features directly from space-delimited corrections."""

import argparse
import csv
import json
import math
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from cedict_to_csv import convert
from pos.annotation import HERE
from pos.segments import analyze, conllu_sentences, scores, spans
from word_context import BOS, EOS, MODEL, contexts, read, save
from .compact import compact as compact_matrix, read_matrix
from .evaluate import scaled
from .prepare import entries, script_tools, sha256
from .train import ROOT, compile_dictionary, run

DATA = Path(__file__).parent / "corrections"
TRAINING = [DATA / name for name in ("train.txt", "more.txt", "contrast.txt", "additional.txt")]


def load(path):
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        words = line.strip().rstrip("。！？!?").split()
        if not words or any(not re.fullmatch(r"[\u3400-\u9fff]+", t) for t in words):
            raise ValueError(f"{path}:{n}: expected space-delimited Han words")
        rows.append(words)
    if not rows:
        raise ValueError(f"No segmented sentences in {path}")
    return rows


def spellings(source):
    """Only unambiguous, reciprocal script pairs can share an identity."""
    partners = defaultdict(set)
    for a, b, *_ in source:
        partners[a].add(b)
        partners[b].add(a)
    result = {}
    for w, others in partners.items():
        if len(others) == 1:
            other, = others
            if len(partners[other]) == 1:
                result[w] = tuple(sorted({w, other}))
                continue
        result[w] = (w,)
    return result


def check(rows, groups, used, family):
    for words in rows:
        for w in words:
            if w not in groups:
                raise ValueError(f"Word absent from CC-CEDICT: {w} in {words}")
        key = family("".join(words))
        if key in used:
            raise ValueError(f"Duplicate or conflicting annotation: {words}")
        used.add(key)


def training_examples(original, additions, groups, family):
    """A local correction replaces an older label without increasing its weight."""
    prior, new = set(), set()
    check(original, groups, prior, family)
    check(additions, groups, new, family)
    keep = [words for words in original if family("".join(words)) not in new]
    return keep + additions, prior | new, len(prior & new)


def disjoint(words, seen, family):
    return [w for w in words if family("".join(w)) not in seen]


def seed(path, phrases, groups, *, unigram=False):
    surfaces = set()
    longest = max(map(len, groups))
    for row in phrases:
        text = "".join(row)
        for i in range(len(text)):
            for j in range(i + 1, min(i + longest, len(text)) + 1):
                if text[i:j] in groups:
                    surfaces.add(text[i:j])
    identities = {group: f"W{i}" for i, group in enumerate(sorted({groups[w] for w in surfaces}))}
    labels = {w: identities[groups[w]] for w in surfaces}
    path.mkdir()
    shutil.copyfile(ROOT / "char.def", path / "char.def")
    (path / "dicrc").write_text("cost-factor = 700\nbos-feature = BOS/EOS\neval-size = 1\n"
                                "unk-eval-size = 1\nconfig-charset = utf8\n", encoding="utf-8")
    template = "UNIGRAM W:%F[0]" if unigram else "BIGRAM PAIR:%L[0]/%R[0]"
    (path / "feature.def").write_text(template + "\n", encoding="utf-8")
    with (path / "rewrite.def").open("x", encoding="utf-8") as out:
        for name in ("unigram", "left", "right"):
            # A unigram model needs just one context, regardless of vocabulary size.
            label = "F" if unigram and name != "unigram" else "$1"
            print(f"[{name} rewrite]\n* {label}\n", file=out)
    (path / "matrix.def").write_text("1 1\n0 0 0\n", encoding="utf-8")
    with (ROOT / "unk.def").open(encoding="utf-8") as f, (path / "unk.def").open("x", encoding="utf-8") as g:
        for row in csv.reader(f):
            print(row[0] + ",0,0,0,UNK", file=g)
    with (path / "words.csv").open("x", encoding="utf-8") as out:
        for w in sorted(surfaces):
            print(f"{w},0,0,0,{labels[w]}", file=out)
    with (path.parent / "train.txt").open("x", encoding="utf-8") as out:
        for row in phrases:
            for w in row:
                print(w, labels[w], sep="\t", file=out)
            print("EOS", file=out)
    return {label: group for group, label in identities.items()}


def learn(path, phrases, groups, cost, *, unigram=False):
    if not math.isfinite(cost) or cost <= 0:
        raise ValueError("Cost must be positive and finite")
    path.mkdir(parents=True, exist_ok=False)
    labels = seed(path / "seed", phrases, groups, unigram=unigram)
    compile_dictionary(path, "seed")
    log = run(path, "train", ["mecab-cost-train", "-p", "1", "-d", "seed", "-c", str(cost),
                              "train.txt", "model"])
    if b"adding virtual node" in log.read_bytes():
        raise ValueError("Correction word missing from seed")
    learned = path / "learned"
    learned.mkdir()
    run(path, "generate", ["mecab-dict-gen", "-d", "seed", "-m", "model", "-o", "learned"])
    return learned, labels


def train(path, phrases, groups, cost=1.0, *, initial_words=(), final_words=()):
    # Many corrections are fragments. Only transfer explicitly requested
    # boundaries. A word used inside a sentence can also be a competing
    # merge in final position, e.g. 十分 (very) versus 十 分 (ten points).
    def attested(words, index):
        wanted = {groups.get(w) for w in words}
        observed = {groups[row[index]] for row in phrases}
        if index == -1 and wanted - observed:
            used = {groups[w] for row in phrases for w in row[:-1]}
            merges = {groups.get(row[-2] + row[-1]) for row in phrases if len(row) >= 2}
            observed.update(used & merges)
        if not wanted.issubset(observed):
            raise ValueError("No training sentence with the requested word at this boundary")
        return wanted

    initial, final = attested(initial_words, 0), attested(final_words, -1)
    learned, labels = learn(path, phrases, groups, cost)

    def context(side):
        data = {}
        for row in (learned / f"{side}-id.def").read_text(encoding="utf-8").splitlines():
            index, label = row.split()
            if label in labels:
                data[int(index)] = labels[label]
        return data

    right, left = context("right"), context("left")
    pairs = {}
    # MeCab matrix.def indexes previous right ID, then next left ID.
    for line in (learned / "matrix.def").read_text(encoding="utf-8").splitlines()[1:]:
        r, l, value = map(int, line.split())
        if value and r in right and l in left:
            pairs[right[r], left[l]] = value
        elif value and l == 0 and right.get(r) in final:
            pairs[right[r], EOS] = value
        elif value and r == 0 and left.get(l) in initial:
            pairs[BOS, left[l]] = value
    if not pairs:
        raise ValueError("No learnable word pairs")
    return pairs


def weighted(pairs, factor):
    if not math.isfinite(factor) or factor < 0:
        raise ValueError("Expected nonnegative finite factor")
    return {k: scaled(v * factor) for k, v in pairs.items() if scaled(v * factor)}


def project(base, out, pairs, *, compact=False, sparse=False):
    """Combine word-pair states with existing POS states, never dropping a reading."""
    previous = {w: x for x, _ in pairs for w in x}
    following = {w: y for _, y in pairs for w in y}
    at_start, at_end = BOS[0] in previous, EOS[0] in following

    def shares_boundary(row):
        return (at_start and int(row[2]) == 0) or (at_end and int(row[1]) == 0)

    if at_start or at_end:
        with (base / "unk.def").open(encoding="utf-8", newline="") as f:
            if any(shares_boundary(row) for row in csv.reader(f) if row):
                raise ValueError("Unknown words must not share the BOS/EOS ID")

    def context(row):
        if shares_boundary(row):
            raise ValueError("Lexical entries must not share the BOS/EOS ID")
        # load() strips these sentence-final marks in the training input.
        terminal = row[4] == "PUNCT" and row[0] in ("。", "！", "？", "!", "?")
        before = EOS if at_end and terminal else following.get(row[0])
        after = BOS if at_start and terminal else previous.get(row[0])
        return before, after, 0

    def transition(r, prev, l, nxt):
        return pairs.get((BOS if at_start and r == 0 else prev, EOS if at_end and l == 0 else nxt), 0)

    return extend(base, out, context, transition, compact=compact, sparse=sparse)


def extend(base, out, context, transition, *, compact=False, sparse=False):
    """Refine MeCab states while retaining each input ID's transitions and unknown rows."""
    out.mkdir(parents=True, exist_ok=False)
    for name in ("dicrc", "char.def", "unk.def", "pos-id.def"):
        if (base / name).is_file():
            shutil.copyfile(base / name, out / name)
    if "node-format-spans" not in (out / "dicrc").read_text(encoding="utf-8"):
        with (out / "dicrc").open("a", encoding="utf-8") as f:
            f.write("\nnode-format-spans = %m\\t\nunk-format-spans = %m\\t\n"
                    "bos-format-spans =\neos-format-spans = \\n\n")

    original = read_matrix(base / "matrix.def", sparse=sparse)
    nr, nl = len(original), len(original[0])
    right = {(i, None): i for i in range(nr)}
    left = {(i, None): i for i in range(nl)}
    changed = total = 0
    with (base / "cedict.csv").open(encoding="utf-8", newline="") as data, (
            out / "cedict.csv").open("x", encoding="utf-8", newline="") as dest:
        writer = csv.writer(dest, lineterminator="\n")
        for row in csv.reader(data):
            old = (int(row[1]), int(row[2]))
            if not (0 <= old[0] < nl and 0 <= old[1] < nr):
                raise ValueError("Unknown context ID in input dictionary")
            before, after, delta = context(row)
            new = (left.setdefault((old[0], before), len(left)),
                   right.setdefault((old[1], after), len(right)))
            if delta:
                row[3] = scaled(int(row[3]) + delta)
            row[1:3] = new
            changed += new != old
            total += 1
            writer.writerow(row)
    if max(len(left), len(right)) > 65535:
        raise ValueError("Too many context IDs")
    stats = {"total": total, "rows_with_pair_context": changed}
    if compact:
        prev_states, next_states = list(right), list(left)

        def cost(i, j):
            r, prev = prev_states[i]
            l, nxt = next_states[j]
            return scaled(original[r][l] + transition(r, prev, l, nxt))

        return {**stats, **compact_matrix(out, len(right), len(left), cost)}
    with (out / "matrix.def").open("x", encoding="utf-8") as matrix:
        print(len(right), len(left), file=matrix)
        for (r, prev), i in right.items():
            for (l, nxt), j in left.items():
                value = original[r][l] + transition(r, prev, l, nxt)
                print(i, j, scaled(value), file=matrix)
    compile_dictionary(out.parent, out.name)
    return {"matrix": [len(right), len(left)], **stats}


def changes(reference, before, after):
    """Summarize regressions even when overall F1 increases. Keep no corpus text."""
    result = dict(changed=0, with_losses=0, lost=0, gained=0)
    for target, x, y in zip(reference, before, after, strict=True):
        if x == y:
            continue
        correct = spans(target)
        old, new = correct & spans(x), correct & spans(y)
        result["changed"] += 1
        result["with_losses"] += bool(old - new)
        result["lost"] += len(old - new)
        result["gained"] += len(new - old)
    return result


def plain(out, pairs):
    """Generate the same sparse matrix and CSV as the root converter."""
    out.mkdir(parents=True)
    reserved = any(x == BOS or y == EOS for x, y in pairs)
    ids, matrix = contexts(pairs, reserve_zero=reserved)
    for name in ("char.def", "unk.def", "dicrc"):
        shutil.copyfile(ROOT / name, out / name)
    if reserved:
        with (ROOT / "unk.def").open(encoding="utf-8") as src, (out / "unk.def").open(
                "w", encoding="utf-8", newline="") as dst:
            writer = csv.writer(dst, lineterminator="\n")
            for row in csv.reader(src):
                writer.writerow([row[0], 1, 1, *row[3:]])
    with (out / "dicrc").open("a", encoding="utf-8") as f:
        f.write("\nnode-format-spans = %m\\t\nunk-format-spans = %m\\t\n"
                "bos-format-spans =\neos-format-spans = \\n\n")
    (out / "matrix.def").write_text(matrix, encoding="utf-8")
    with (ROOT / "cedict_ts.u8").open(encoding="utf-8") as src, (
            out / "cedict.csv").open("x", encoding="utf-8", newline="") as f:
        _, total = convert(src, f, context_ids=ids, default_context=int(reserved))
    compile_dictionary(out.parent, out.name)
    return {"total": total, "pairs": len(pairs), "surfaces": len(ids),
            "contexts": len(set(ids.values())) + 1 + int(reserved)}


def experiment(out, files, checks, dev, cost, factor, additions=(), *, initial_words=(), final_words=()):
    source = entries()
    groups = spellings(source)
    _, family = script_tools(source)
    original = [row for path in files for row in load(path)]
    extra = [row for path in additions for row in load(path)]
    train_rows, seen, replaced = training_examples(original, extra, groups, family)
    rows = {"train": train_rows}
    if extra:
        rows["added"] = extra  # A subset of training, never a held-out score.
    for path in checks:
        if path.stem in rows or path.stem in ("short", "gsd"):
            raise ValueError(f"Use distinct evaluation names: {path.stem}")
        rows[path.stem] = load(path)
        check(rows[path.stem], groups, seen, family)
    references = {"short": load(HERE / "short.txt")}
    if dev:
        references["gsd"] = list(conllu_sentences(dev))
    excluded = {}
    for name, examples in references.items():
        remaining = disjoint(examples, seen, family)
        excluded[name] = len(examples) - len(remaining)
        if remaining:
            rows[name] = remaining
    out.mkdir(parents=True, exist_ok=False)
    learned = weighted(train(out / "training", rows["train"], groups, cost,
                             initial_words=initial_words, final_words=final_words), factor)
    save(out / "model.tsv", learned)
    inputs = [*files, *additions, *checks, HERE / "short.txt", ROOT / "cedict_ts.u8"]
    if extra:
        inputs.append(MODEL)
    if dev:
        inputs.append(dev)
    names = Counter(f.name for f in inputs)
    hashes = {f.name if names[f.name] == 1 else f"{i}/{f.name}": sha256(f) for i, f in enumerate(inputs)}
    result = {"inputs": hashes, "cost": cost, "factor": factor,
              "model_sha256": sha256(out / "model.tsv"), "excluded": excluded, "replaced": replaced,
              "baseline": "bundled" if extra else "short", "changes": {}}
    if initial_words:
        result["initial_words"] = list(initial_words)
    if final_words:
        result["final_words"] = list(final_words)
    before = {}
    for name, links in (("before", read() if extra else {}), ("after", read(out / "model.tsv"))):
        dimension = plain(out / name, links)
        metrics = {}
        for split, reference in rows.items():
            got = analyze(out / name, reference)
            metrics[split] = scores(reference, got)
            if split != "gsd":
                metrics[split]["misses"] = [{"expected": " ".join(a), "actual": " ".join(b)}
                                            for a, b in zip(reference, got, strict=True) if a != b]
            if name == "before":
                before[split] = got
            else:
                result["changes"][split] = changes(reference, before[split], got)
        result[name] = {"setup": dimension, "metrics": metrics}
    (out / "report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    fit = actions.add_parser("train", help="estimate boundary corrections with mecab-cost-train")
    fit.add_argument("out", type=Path)
    fit.add_argument("--train", type=Path, nargs="+", default=TRAINING)
    fit.add_argument("--add", type=Path, action="append", default=[],
                     help="add corrections, replacing earlier labels of the same sentence family")
    fit.add_argument("--check", type=Path, nargs="+", default=[])
    fit.add_argument("--gsd-dev", type=Path)
    fit.add_argument("--final-words", nargs="+", default=[],
                     help="retain learned final costs for observed endings or competing two-token merges")
    fit.add_argument("--initial-words", nargs="+", default=[], help="retain learned costs at sentence start")
    fit.add_argument("--cost", type=float, default=5.0)
    fit.add_argument("--factor", type=float, default=1.5)
    apply = actions.add_parser("apply", help="add a trained model to a POS dictionary")
    apply.add_argument("model", type=Path)
    apply.add_argument("base", type=Path, help="a compiled POS directory with CSV, defs and no pair adjustments")
    apply.add_argument("out", type=Path)
    apply.add_argument("--compact", action="store_true", help="share equivalent context IDs and verify all costs")
    args = parser.parse_args()
    if args.action == "train":
        report = experiment(args.out, args.train, args.check, args.gsd_dev, args.cost, args.factor,
                            args.add, initial_words=args.initial_words, final_words=args.final_words)
        print("baseline", report["baseline"], "replaced", report["replaced"], "excluded", report["excluded"])
        for name in ("before", "after"):
            print(name, report[name]["setup"])
            for split, values in report[name]["metrics"].items():
                print(split, values["exact"], "/", values["sentences"], values["f1"])
    else:
        print(project(args.base, args.out, read(args.model), compact=args.compact))

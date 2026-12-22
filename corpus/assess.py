"""Compare the original, short-unit and packaged dictionaries on the same inputs."""
import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from pos.annotation import HERE
from pos.pilot import unique_fields
from pos.segments import analyze, scores
from .bundle import BINARIES, SOURCES
from .correct import DATA, changes, load
from .heldout import oov
from .parallel import paired_interval
from .evaluate import contextual
from .polyphones import blocks, examples, hashes, nodes, predict, score, spelling_scores
from .preferences import FORM_DEV, cue_rows, cue_texts
from .prepare import entries, script_tools, sha256, ud
from .tags import measure, predict as predict_tags, tag_options
from .teacher import contrasts, read_rows
from .train import ROOT, compile_dictionary

ORIGINAL = "61e2794c475313adf241b739fcde8acb4520c1ea"
NAMES = ("original", "short", "qwen4")
SPANS = "\nnode-format-spans = %m\\t\nunk-format-spans = %m\\t\nbos-format-spans =\neos-format-spans = \\n\n"


def unpack(archive, destination):
    """Only copy verified dictionary sources, never paths specified by the archive."""
    with zipfile.ZipFile(archive) as data:
        if len(set(data.namelist())) != len(data.namelist()):
            raise ValueError("Duplicate members in dictionary archive")
        # The Git snapshot is flat. Release ZIPs keep the sources under one versioned directory.
        names = [n for n in data.namelist() if n.rsplit("/", 1)[-1] == "manifest.json"]
        if len(names) != 1:
            raise ValueError("Expected one dictionary manifest")
        prefix = names[0].removesuffix("manifest.json")
        if prefix and not re.fullmatch(r"cc-cedict-mecab-[0-9]+\.[0-9]+\.[0-9]+-source/", prefix):
            raise ValueError("Expected a dictionary source archive")
        manifest = json.loads(data.read(names[0]), object_pairs_hook=unique_fields)
        if prefix and prefix != f"cc-cedict-mecab-{manifest.get('version')}-source/":
            raise ValueError("Dictionary version differs from the archive directory")
        if manifest["source_sha256"] != sha256(ROOT / "cedict_ts.u8"):
            raise ValueError("Archive belongs to a different dictionary snapshot")
        for name in SOURCES:
            path = destination / name
            with data.open(prefix + name) as f, path.open("xb") as g:
                shutil.copyfileobj(f, g)
            if sha256(path) != manifest["source_files"][name]:
                raise ValueError(f"Source file changed in archive: {name}")
    return manifest


def dictionaries(parent, archive):
    paths = {name: parent / name for name in NAMES}
    for name, d in paths.items():
        d.mkdir()
        if name == "qwen4":
            manifest = unpack(archive, d)
        else:
            for filename in ("cedict.csv", "char.def", "dicrc", "matrix.def", "unk.def"):
                if name == "original":
                    with (d / filename).open("xb") as f:
                        subprocess.run(["git", "show", f"{ORIGINAL}:{filename}"], cwd=ROOT, stdout=f, check=True)
                else:
                    shutil.copyfile(ROOT / filename, d / filename)
            # Add a raw surface output format without changing the analysis.
            with (d / "dicrc").open("a", encoding="utf-8") as f:
                f.write(SPANS)
        compile_dictionary(parent, name)
    return paths, manifest


def text_of(tokens):
    return "".join(t[0] for t in tokens)


def inputs(directory, split):
    paths = {k: directory / f"zh_{k}-ud-{split}.conllu" for k in ("gsd", "gsdsimp")}
    if split == "test":
        paths["pud"] = directory / "zh_pud-ud-test.conllu"
    views = {name: ud(p) for name, p in paths.items()}
    if (views["gsd"].keys() != views["gsdsimp"].keys()
            or any(not k.startswith("zhgsd/" + split) for k in views["gsd"])
            or any(not k.startswith(("pud/n", "pud/w")) for k in views.get("pud", {}))):
        raise ValueError("Unexpected evaluation data")
    digests = {p.name: sha256(p) for p in paths.values()}
    digests.update(hashes(directory / "cpp", split))
    return views, examples(directory / "cpp", split), digests


def exclusions(views, cpp, family, used):
    """Exclude entire sentence families, including the other spelling and duplicates."""
    seen = set(used)
    omit = {"gsd": [], "cpp": []}
    for k, sentence in views["gsd"].items():
        keys = {family(text_of(tokens)) for tokens in (sentence, views["gsdsimp"][k])}
        if not seen.isdisjoint(keys):
            omit["gsd"].append(k)
        seen.update(keys)
    if "pud" in views:
        omit["pud"] = []
        for k, sentence in views["pud"].items():
            key = family(text_of(sentence))
            if key in seen:
                omit["pud"].append(k)
            seen.add(key)
    for i, (text, _, _) in enumerate(cpp):
        key = family(text)
        if key in seen:
            omit["cpp"].append(i)
        seen.add(key)
    return omit


def partition(directory, split, teachers, protected, views, cpp):
    reference = json.loads((DATA.parent / "results/protection.json").read_text(encoding="utf-8"))
    if sha256(protected) != reference["pair_sha256"]:
        raise ValueError("Expected the same protected training pairs used for the dictionary")
    train = tuple(ud(directory / f"zh_{n}-ud-train.conllu") for n in ("gsd", "gsdsimp"))
    _, family = script_tools(entries(), train)
    used = set()
    for r in read_rows(teachers):
        if r["split"] != "train" or r["issues"] or family(r["text"]) != r["family"]:
            raise ValueError("Expected the revised training file")
        used.add(r["family"])
    for p in [*DATA.glob("*.txt"), HERE / "short.txt", protected]:
        used.update(family("".join(words)) for words in load(p))
    used.update(family(r["text"]) for r in contrasts())
    used.update(family(text) for text in cue_texts())
    used.update(family(line.split("\t")[4]) for line in
                (HERE / "frames.tsv").read_text(encoding="utf-8").splitlines()[1:])
    for part in (("train", "dev") if split == "test" else ("train",)):
        for i, name in enumerate(("gsd", "gsdsimp")):
            view = train[i] if part == "train" else ud(directory / f"zh_{name}-ud-dev.conllu")
            used.update(family(text_of(row)) for row in view.values())
        used.update(family(text) for text, _, _ in examples(directory / "cpp", part))
    return exclusions(views, cpp, family, used)


def keep(views, cpp, omit):
    rows = {}
    for name, view in views.items():
        skipped = omit["pud" if name == "pud" else "gsd"]
        remove = set(skipped)
        if not remove <= view.keys() or len(remove) != len(skipped):
            raise ValueError("Invalid sentence exclusions")
        keys = views["gsd"] if name == "gsdsimp" else view
        rows[name] = [view[k] for k in keys if k not in remove]
    remove = set(omit["cpp"])
    if (any(type(i) is not int for i in remove) or len(remove) != len(omit["cpp"])
            or not remove <= set(range(len(cpp)))
            or len(remove) == len(cpp) or not all(rows.values())):
        raise ValueError("Invalid CPP exclusions or empty evaluation set")
    return rows, [r for i, r in enumerate(cpp) if i not in remove]


def segmentation(paths, tokens, vocabulary, tags):
    gold = [[w[0] for w in line] for line in tokens]
    output = {name: analyze(d, gold) for name, d in paths.items()}
    stats = {name: {**scores(gold, result), "oov": oov(tokens, result, vocabulary)}
             for name, result in output.items()}
    for name in ("original", "short"):
        first, final = output[name], output["qwen4"]
        stats["change_from_" + name] = {**changes(gold, first, final),
                                       "f1_interval": paired_interval(gold, first, final)}
    joint = measure(tokens, predict_tags(paths["qwen4"], tokens), tags)
    if joint["segmentation_f1"] != stats["qwen4"]["f1"]:
        raise ValueError("POS scoring and boundary scoring disagree")
    stats["qwen4"]["upos"] = joint
    return stats


def conversions(paths, rows):
    # The original drops unknown characters, including punctuation. Compare
    # conversions only between the two versions that preserve these characters.
    matched = [(x, y) for a, b in zip(rows["gsd"], rows["gsdsimp"], strict=True)
               if len(x := text_of(a)) == len(y := text_of(b))]
    if not matched or any(c.isspace() for pair in matched for text in pair for c in text):
        raise ValueError("Expected paired script examples without whitespace")
    trad, simp = zip(*matched)
    scores = {"unaligned": len(rows["gsd"]) - len(matched)}
    for fmt, inputs, target in [("traditional", simp, trad), ("simplified", trad, simp)]:
        scores[fmt] = {}
        for name in ("short", "qwen4"):
            raw = subprocess.run(["mecab", "-r", os.devnull, "-d", str(paths[name]), "-O" + fmt],
                                 input="\n".join(inputs) + "\n", encoding="utf-8", capture_output=True,
                                 check=True).stdout
            guesses = [line.replace(" ", "") for line in raw.splitlines()]
            scores[fmt][name] = spelling_scores(inputs, target, guesses)
    return scores


def reading_span(text, i, target, analysis):
    """Compare the target syllables even if the decoder kept a larger lexical unit."""
    if not target or not text.startswith(target, i):
        raise ValueError("Diagnostic target changed")
    result = []
    for start, end, fields in nodes(text, analysis):
        a, b = max(i, start), min(i + len(target), end)
        if a < b:
            pin = fields.split(",", 5)[4].split()
            if len(pin) != end - start or pin == ["*"]:
                return None
            result.extend(pin[a-start:b-start])
    return " ".join(result) if len(result) == len(target) else None


def form_scores(directory, cases):
    """Check the inferred traditional character and its syllable at the marked position."""
    correct_form = correct_pin = 0
    misses = []
    for row, block in zip(cases, blocks(directory, cases), strict=True):
        text, i, word, (traditional, _, pin), _ = row
        if len(word) != 1 or len(traditional) != 1:
            raise ValueError("Expected one marked character")
        actual = None
        for start, end, fields in nodes(text, block):
            if start <= i < end:
                converted = fields.split(",", 7)[5]
                if len(converted) == end - start:
                    actual = converted[i-start]
        reading = reading_span(text, i, word, block)
        correct_form += actual == traditional
        correct_pin += reading == pin
        if actual != traditional or reading != pin:
            misses.append({"text": text, "position": i, "traditional": actual, "pinyin": reading})
    return {"total": len(cases), "traditional": correct_form, "pinyin": correct_pin,
            "both": len(cases) - len(misses), "misses": misses}


def diagnostics(paths):
    # Local examples used for model development, separate from test metrics.
    probes = [HERE / "short.txt", *sorted(DATA.glob("*dev.txt"))]
    local = {}
    for path in probes:
        gold = load(path)
        local[path.stem] = {name: scores(gold, analyze(d, gold)) for name, d in paths.items()}
    cases = list(contrasts())
    sentences = [(r["text"],) for r in cases]
    agreement = {}
    for name, d in paths.items():
        misses = []
        for r, analysis in zip(cases, blocks(d, sentences), strict=True):
            exp = r["expected"]
            pin = reading_span(r["text"], exp["start"], exp["w"], analysis)
            if pin != exp["pinyin"]:
                misses.append({"id": r["id"], "pinyin": pin})
        agreement[name] = {"correct": len(cases) - len(misses), "total": len(cases), "misses": misses}
    forms = list(cue_rows(FORM_DEV, spelling=True, probe=True))
    return {"short_units": local, "pinyin_at_target": agreement,
            "forms": {name: form_scores(d, forms) for name, d in paths.items()},
            "qwen4_strict": contextual(paths["qwen4"])}


def sample(directory, archive, split, teachers=None, protected=None, replay=None):
    views, cpp, checksums = inputs(directory, split)
    checks = {"split": split, "original_git": ORIGINAL, "archive_sha256": sha256(archive),
              "short_sha256": {n: sha256(ROOT / n) for n in ("cedict.csv", "matrix.def", "unk.def",
                                                             "char.def", "dicrc")},
              "evaluation_sha256": checksums,
              "diagnostic_sha256": {p.name: sha256(p) for p in [
                  HERE / "contrasts.tsv", HERE / "short.txt", FORM_DEV, *sorted(DATA.glob("*dev.txt"))]}}
    if replay:
        previous = json.loads(replay.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        if previous["inputs"] != checks:
            raise ValueError("Model or evaluation data changed since the published run")
        omit = previous["excluded"]
    else:
        if not teachers or not protected:
            raise ValueError("Use --teachers and --protected to exclude training data, or --replay")
        omit = partition(directory, split, teachers, protected, views, cpp)
    rows, marked = keep(views, cpp, omit)
    return rows, marked, {"inputs": checks, "excluded": omit}


def evaluate(directory, archive, split, teachers=None, protected=None, replay=None):
    rows, marked, setup = sample(directory, archive, split, teachers, protected, replay)
    with tempfile.TemporaryDirectory() as tmp:
        paths, manifest = dictionaries(Path(tmp), archive)
        if split == "test" and manifest["lexicon"]["coverage"]["entries"] != manifest["csv"]["originals"]:
            raise ValueError("Use --split dev for incomplete dictionaries")
        if not replay and sha256(teachers) != manifest["annotations_sha256"]:
            raise ValueError("The dictionary used different teacher sentences")
        tags = tag_options(paths["qwen4"])
        vocabulary, sizes = set(), {}
        for name, d in paths.items():
            sizes[name] = sum((d / p).stat().st_size for p in BINARIES)
            with (d / "cedict.csv").open(encoding="utf-8", newline="") as f:
                vocabulary.update(row[0] for row in csv.reader(f))
        ud_scores = {name: segmentation(paths, tokens, vocabulary, tags) for name, tokens in rows.items()}
        script_scores = conversions(paths, rows)
        readings = {name: [x for x, _ in predict(d, marked)] for name, d in paths.items()}
        cpp_scores = {k: score(marked, data, readings["short"]) for k, data in readings.items()}
        local = diagnostics(paths)
    return {**setup, "binary_bytes": sizes, "segmentation": ud_scores,
            "conversion": script_scores, "cpp": cpp_scores, "development": local}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--split", choices=("dev", "test"), default="test")
    parser.add_argument("--teachers", type=Path)
    parser.add_argument("--protected", type=Path)
    parser.add_argument("--replay", type=Path, help="reuse the frozen exclusions without the training texts")
    args = parser.parse_args()
    result = evaluate(args.directory, args.archive, args.split, args.teachers, args.protected, args.replay)
    with args.out.open("x", encoding="utf-8") as f:
        print(json.dumps(result, indent=2, ensure_ascii=False), file=f)
    for name, view in result["segmentation"].items():
        print(name, *[round(view[k]["f1"], 6) for k in NAMES], "joint", round(view["qwen4"]["upos"]["labeled_f1"], 6))
    print("cpp", *[round(result["cpp"][k]["accuracy"], 6) for k in NAMES])

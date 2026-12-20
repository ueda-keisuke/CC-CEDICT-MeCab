"""Compare short and legacy costs with the actual MeCab decoder."""
import argparse
import os
import shutil
import subprocess
import tempfile
from itertools import accumulate
from pathlib import Path

from cedict_to_csv import convert

ROOT = Path(__file__).resolve().parents[1]


def conllu_sentences(path):
    """FORM strings from integer token IDs, ignoring spaces between tokens."""
    words = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                fields = line.split("\t")
                if fields[0].isdigit():
                    words.append(fields[1])
            elif words:
                yield words
                words = []
    if words:
        yield words


def analyze(directory, reference):
    # Use the raw surfaces, including unknown words. Do not convert scripts.
    text = "".join("".join(sentence) + "\n" for sentence in reference)
    result = subprocess.run(["mecab", "-r", os.devnull, "-d", str(directory), "-Ospans"],
                            input=text, capture_output=True, encoding="utf-8", check=True)
    sentences = [line.split("\t")[:-1] for line in result.stdout.splitlines()]
    if len(sentences) != len(reference):
        raise ValueError("MeCab returned a different number of sentences")
    for ref, got in zip(reference, sentences):
        if "".join(ref) != "".join(got):
            raise ValueError(f"Surface mismatch: {ref} vs {got}")
    return sentences


def decode(reference, short, *, bundled=False):
    with tempfile.TemporaryDirectory() as name:
        path = Path(name)
        for file in ("char.def", "unk.def", "dicrc"):
            shutil.copyfile(ROOT / file, path / file)
        with (path / "dicrc").open("a", encoding="utf-8") as out:
            out.write("\nnode-format-spans = %m\\t\nunk-format-spans = %m\\t\n"
                      "bos-format-spans =\neos-format-spans = \\n\n")
        if bundled:
            for file in ("cedict.csv", "matrix.def"):
                shutil.copyfile(ROOT / file, path / file)
        else:
            (path / "matrix.def").write_text("1 1\n0 0 0\n", encoding="utf-8")
            with (ROOT / "cedict_ts.u8").open(encoding="utf-8") as src, (
                    path / "cedict.csv").open("w", encoding="utf-8", newline="") as dst:
                convert(src, dst, short=short)
        subprocess.run(["mecab-dict-index", "-f", "utf-8", "-t", "utf-8"],
                       cwd=path, capture_output=True, check=True)
        return analyze(path, reference)


def spans(words):
    ends = list(accumulate(map(len, words)))
    return set(zip([0] + ends, ends))


def scores(reference, predicted):
    tp = ref = pred = exact = 0
    for left, right in zip(reference, predicted):
        tp += len(spans(left) & spans(right))
        ref += len(left)
        pred += len(right)
        exact += left == right
    return dict(sentences=len(reference), exact=exact, reference=ref, predicted=pred,
                correct=tp, precision=tp / pred, recall=tp / ref, f1=2 * tp / (ref + pred))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conllu", type=Path, help="compare with a UD file instead of the examples")
    parser.add_argument("--diff", action="store_true", help="show changed analyses")
    args = parser.parse_args()
    if args.conllu:
        gold = list(conllu_sentences(args.conllu))
    else:
        gold = [line.split() for line in (ROOT / "pos/short.txt").read_text(
            encoding="utf-8").splitlines() if line.strip()]
    old = decode(gold, False)
    new = decode(gold, True)
    bundled = decode(gold, True, bundled=True)
    print("legacy", scores(gold, old))
    print("short", scores(gold, new))
    print("bundled", scores(gold, bundled))
    print("changes from short to bundled", sum(a != b for a, b in zip(new, bundled, strict=True)))
    if args.diff:
        for ref, a, b, c in zip(gold, old, new, bundled, strict=True):
            if a != b or b != c:
                print(" / ".join(" ".join(words) for words in [ref, a, b, c]))

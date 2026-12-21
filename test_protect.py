import json
import shutil
import tempfile
import unittest
from pathlib import Path

from corpus.correct import DATA, TRAINING, load, plain
from corpus.prepare import sha256
from corpus.protect import ADDITIONS, CONTRASTS, overlap, protective_pairs
from pos.segments import ROOT, analyze
from word_context import read


class ProtectivePairsTest(unittest.TestCase):
    def test_only_adjacent_matches_and_one_family_across_scripts(self):
        ref = [["彈", "吉他", "的", "人"], ["弹", "吉他", "的", "人"]]
        after = [["彈", "吉", "他", "的", "人"], ["弹", "吉", "他", "的", "人"]]
        known = {"弹", "彈", "吉他", "的", "人"}

        def family(text):
            return text.replace("彈", "弹")

        self.assertEqual(protective_pairs(ref, ref, after, known, family, set()),
                         [["彈", "吉他"], ["吉他", "的"]])
        self.assertEqual(protective_pairs(ref, ref, after, known, family, {"弹吉他"}), [["吉他", "的"]])
        self.assertEqual(protective_pairs(ref, ref, after, {"吉他"}, family, set()), [])
        self.assertEqual(protective_pairs(ref, after, after, known, family, set()), [])
        self.assertEqual(overlap(ref, ref, after), {"lost": 2, "gained": 0})

    def test_wrong_neighbor_unknown_word_or_modified_text_is_rejected(self):
        ref = [["演奏", "吉他", "的"]]
        old = [["演", "奏", "吉他", "的"]]
        new = [["演奏", "吉", "他", "的"]]
        vocab = set(ref[0])
        self.assertEqual(protective_pairs(ref, old, new, vocab, str, set()), [["吉他", "的"]])
        with self.assertRaisesRegex(ValueError, "source text"):
            protective_pairs(ref, old, [["演奏", "吉他"]], vocab, str, set())

    def test_model_and_reports_agree(self):
        report = json.loads((ROOT / "corpus/results/protection.json").read_text(encoding="utf-8"))
        selected = report["refined"]
        path = DATA / "paired.tsv"
        self.assertEqual(selected["model_sha256"], sha256(path))
        self.assertEqual(selected["after"]["setup"]["pairs"], len(read(path)))
        paths = [*TRAINING, ADDITIONS, CONTRASTS]
        for p in paths:
            self.assertEqual(report["inputs"][p.name], sha256(p))
        self.assertEqual(selected["after"]["metrics"]["train"]["sentences"],
                         sum(len(load(p)) for p in paths) + report["pair_count"])

    @unittest.skipUnless(shutil.which("mecab") and shutil.which("mecab-dict-index"),
                         "requires MeCab and its dictionary compiler")
    def test_contrasts_do_not_split_place_names_or_idioms(self):
        cases = [row for path in [*TRAINING, ADDITIONS, CONTRASTS, DATA / "short-dev.txt",
                                  DATA / "dev.txt", ROOT / "pos/short.txt"] for row in load(path)]
        cases += [["台中", "的", "天氣"], ["吉他", "的", "音色"], ["一語中的"], ["字典", "中", "的", "詞語"]]
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / "dictionary"
            plain(directory, read(DATA / "paired.tsv"))
            self.assertEqual(analyze(directory, cases), cases)

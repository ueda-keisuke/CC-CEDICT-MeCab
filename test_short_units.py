import csv
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from cedict_to_csv import convert
from pos.segments import ROOT, decode, scores
from short_units import attested_units, unit_plan, vocabulary_for

SOURCE = """#! entries=5
北京 北京 [Bei3 jing1] /Beijing/
大學 大学 [da4 xue2] /university/
北京大學 北京大学 [Bei3 jing1 Da4 xue2] /Peking University/
北 北 [bei3] /north/
京 京 [jing1] /capital/
"""


class ShortUnitsTest(unittest.TestCase):
    def test_costs_only_and_legacy(self):
        def build(short):
            out = io.StringIO()
            convert(io.StringIO(SOURCE), out, short=short)
            return {r[0]: r for r in csv.reader(io.StringIO(out.getvalue()))}

        old, new = build(False), build(True)
        self.assertEqual(old.keys(), new.keys())
        for word in old:
            self.assertEqual(old[word][:3] + old[word][4:], new[word][:3] + new[word][4:])
        for word in ("大學", "大学"):
            for rows, wins in [(old, False), (new, True)]:
                self.assertEqual(int(rows["北京"][3]) + int(rows[word][3]) <
                                 int(rows["北京" + word][3]), wins)

    def test_cuts_require_aligned_spellings_and_tones(self):
        key = ("北京大學", "北京大学", "Bei3 jing1 Da4 xue2")
        words = vocabulary_for([("北京", "北京", "Bei3 jing1"), ("大學", "大学", "da4 xue2")])
        self.assertTrue(attested_units(key, [2], words))
        for cuts in ([], [1], [2, 2], [2, 1], [4], [0], [-1], [True]):
            self.assertFalse(attested_units(key, cuts, words))
        self.assertFalse(attested_units((*key[:2], "bei3 jing1 da4 xue3"), [2], words))
        self.assertFalse(attested_units((key[0], key[0], key[2]), [2], words))

    def test_idioms_cannot_be_forced_apart(self):
        key = ("甲乙丙丁", "甲乙丙丁", "jia3 yi3 bing3 ding1")
        parts = [("甲乙", "甲乙", "jia3 yi3", "A/"), ("丙丁", "丙丁", "bing3 ding1", "B/")]
        self.assertIn(key, unit_plan([*parts, (*key, "A and B/")])[0])
        self.assertNotIn(key, unit_plan([*parts, (*key, "a saying (idiom)/")], {key: [2]})[0])

    @unittest.skipUnless(shutil.which("mecab") and shutil.which("mecab-dict-index"),
                         "requires the MeCab CLI and compiler")
    def test_default_dictionary_in_context(self):
        ref = [line.split() for line in (ROOT / "pos/short.txt").read_text(
            encoding="utf-8").splitlines() if line.strip()]
        got = decode(ref, True)
        self.assertEqual(got, ref)
        self.assertEqual(scores(ref, got)["f1"], 1)

    @unittest.skipUnless(shutil.which("mecab") and shutil.which("mecab-dict-index"),
                         "requires the MeCab CLI and compiler")
    def test_unknown_tokens_round_trip_in_both_output_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for name in ("dicrc", "char.def", "matrix.def", "unk.def"):
                shutil.copyfile(ROOT / name, path / name)
            with (path / "tiny.csv").open("w", encoding="utf-8", newline="") as out:
                convert(io.StringIO(SOURCE), out)
            subprocess.run(["mecab-dict-index", "-f", "utf-8", "-t", "utf-8"],
                           cwd=path, capture_output=True, check=True)

            def run(mode, text):
                return subprocess.run(["mecab", "-r", os.devnull, "-d", tmp, "-O" + mode],
                                      input=text + "\n", encoding="utf-8", capture_output=True,
                                      check=True).stdout

            self.assertEqual(run("simplified", "大學Zzzyyy。").split(), ["大学", "Zzzyyy", "。"])
            self.assertEqual(run("traditional", "大学Zzzyyy。").split(), ["大學", "Zzzyyy", "。"])
            self.assertEqual(run("cedict", "。"), "。\t,,,,,。,。,\nEOS\n")

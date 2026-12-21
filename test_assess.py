import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from corpus.assess import exclusions, form_scores, keep, reading_span, unpack
from corpus.bench import workload
from corpus.bundle import SOURCES
from corpus.prepare import sha256
from corpus.train import ROOT


class ReleaseComparisonTest(unittest.TestCase):
    def setUp(self):
        self.views = {
            "gsd": {"a": [("行",)], "b": [("讀",)], "c": [("飛",)]},
            "gsdsimp": {"b": [("读",)], "a": [("行",)], "c": [("飞",)]},
            "pud": {"n": [("行",)], "x": [("銀",)], "y": [("銀",)]},
        }
        self.cpp = [("读", 0, "du2"), ("飛", 0, "fei1"), ("去", 0, "qu4"), ("去", 0, "qu4")]

    def test_same_reading_can_have_wrong_spelling_and_vice_versa(self):
        rows = [("吃面", 1, "面", ("麵", "面", "mian4"), (None, None)),
                ("干了", 0, "干", ("幹", "干", "gan4"), (None, None)),
                ("头发", 1, "发", ("髮", "发", "fa5"), (None, None))]
        results = ["吃面\t,,,,chi1 mian4,吃面,吃面,\n",
                   "干\t,,,,gan1,幹,干,\n了\t,,,,le5,了,了,\n",
                   "头发\t,,,,tou2 fa5,頭髮,头发,\n"]
        with patch("corpus.assess.blocks", return_value=results):
            score = form_scores(None, rows)
        self.assertEqual((score["traditional"], score["pinyin"], score["both"]), (2, 2, 1))
        self.assertEqual([r["text"] for r in score["misses"]], ["吃面", "干了"])

    def test_keep_pair_order_and_deduplicate_across_splits_and_scripts(self):
        omit = exclusions(self.views, self.cpp, str, {"读"})
        self.assertEqual(omit, {"gsd": ["b"], "pud": ["n", "y"], "cpp": [0, 1, 3]})
        rows, cpp = keep(self.views, self.cpp, omit)
        self.assertEqual(rows["gsd"], [[("行",)], [("飛",)]])
        self.assertEqual(rows["gsdsimp"], [[("行",)], [("飞",)]])
        self.assertEqual(rows["pud"], [[("銀",)]])
        self.assertEqual(cpp, [self.cpp[2]])

    def test_stale_or_duplicated_exclusions_are_rejected(self):
        omit = {"gsd": [], "pud": [], "cpp": []}
        for invalid in ({"cpp": [4]}, {"cpp": [False]}, {"cpp": [1, 1]}, {"pud": ["n", "x", "y"]},
                        {"gsd": ["missing"]}, {"gsd": ["a", "a"]}):
            with self.assertRaises(ValueError):
                keep(self.views, self.cpp, {**omit, **invalid})

    def test_timing_repeats_whole_views_and_counts_characters(self):
        lines, block, stats = workload({"first": [[("價",), ("錢",)]], "second": [[("价钱",)]]}, 5)
        self.assertEqual(lines, ["價錢", "价钱"])
        self.assertEqual(block, "價錢\n价钱\n".encode())
        self.assertEqual(stats, {"views": {"first": 1, "second": 1}, "repetitions": 3,
                                 "sentences": 6, "characters": 12})
        for rows in ({}, {"empty": [[]]}, {"space": [[("a b",)]]}):
            with self.assertRaises(ValueError):
                workload(rows, 1)
        with self.assertRaises(ValueError):
            workload({"first": [[("a",)]]}, 0)

    def test_target_reading_is_independent_of_compound_boundaries(self):
        compound = "道观\tNOUN,COMMON,*,WORD,dao4 guan4,道觀,道观\n"
        split = "道\tNOUN,COMMON,*,WORD,dao4,道,道\n观\tNOUN,COMMON,*,WORD,guan4,觀,观\n"
        for analysis in (compound, split):
            self.assertEqual(reading_span("道观", 1, "观", analysis), "guan4")
            self.assertEqual(reading_span("道观", 0, "道观", analysis), "dao4 guan4")
        self.assertIsNone(reading_span("道观", 1, "观", compound.replace("dao4 ", "")))
        with self.assertRaises(ValueError):
            reading_span("道观", 0, "观", compound)

    def test_only_unpack_checked_source_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample = root / "source"
            sample.write_bytes(b"data")
            manifest = {"source_sha256": sha256(ROOT / "cedict_ts.u8"),
                        "source_files": {name: sha256(sample) for name in SOURCES}}
            dest = root / "dictionary"
            dest.mkdir()
            path = root / "test.zip"
            with zipfile.ZipFile(path, "w") as f:
                f.writestr("manifest.json", json.dumps(manifest))
                for name in SOURCES:
                    f.writestr(name, b"data")
                f.writestr("../other", b"ignored")
            self.assertEqual(unpack(path, dest), manifest)
            self.assertFalse((root / "other").exists())
            self.assertEqual({p.name for p in dest.iterdir()}, set(SOURCES))
            with zipfile.ZipFile(path, "w") as f:
                f.writestr("manifest.json", json.dumps(manifest))
                f.writestr("cedict.csv", b"different")
            broken = root / "changed"
            broken.mkdir()
            with self.assertRaises(ValueError):
                unpack(path, broken)

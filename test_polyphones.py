import csv
import io
import json
import math
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cedict_to_csv import convert
from corpus.calibrate import eligible, log_penalties, rank
from corpus.polyphones import examples, extract, marked, score, spelling_scores, standalone
from corpus.prepare import sha256
from corpus.train import ROOT, write_seed
from corpus.transfer import frozen
from pos.source import Source
from short_units import reading_preferences


ROWS = [
    ("觀", "观", "Guan4", "surname Guan/"),
    ("觀", "观", "guan1", "view/"),
    ("觀", "观", "guan4", "monastery/"),
    ("主觀", "主观", "zhu3 guan1", "subjective/"),
    ("客觀", "客观", "ke4 guan1", "objective/"),
    ("道觀", "道观", "dao4 guan4", "Taoist temple/"),
]


def make_csv(**kwargs):
    data = f"#! entries={len(ROWS)}\n" + "".join(
        f"{t} {s} [{p}] /{gloss}\n" for t, s, p, gloss in ROWS)
    out = io.StringIO()
    convert(io.StringIO(data), out, **kwargs)
    return list(csv.reader(io.StringIO(out.getvalue())))


class ReadingTests(unittest.TestCase):
    def test_standalone_filters_compounds_without_copying_seed_predictions(self):
        samples = [("三行", 1, "hang2"), ("银行", 1, "hang2"), ("他得走", 1, "dei3")]
        guesses = [[(("xing2", 1), []), (("hang2", 2), [])], [(("de2", 1), [])]]
        with patch("corpus.polyphones.predict", side_effect=guesses) as predict:
            self.assertEqual(list(standalone("seed", samples, batch=2)), [samples[0], samples[2]])
            self.assertEqual(predict.call_count, 2)
        with self.assertRaises(ValueError):
            list(standalone("seed", samples, batch=0))

    def test_smoothed_penalty_keeps_the_winner_and_discriminates_case(self):
        bias = log_penalties(ROWS)
        for w in ("觀", "观"):
            self.assertNotIn((w, "觀", "观", "guan1"), bias)
            self.assertAlmostEqual(bias[w, "觀", "观", "guan4"], math.log(3 / 2))
            self.assertAlmostEqual(bias[w, "觀", "观", "Guan4"], math.log(3))
        self.assertFalse(log_penalties(ROWS[:-2]))

    def test_short_examples_and_both_dev_metrics_are_required(self):
        def stats(exact=40, f1=0.8, accuracy=0.9):
            return {"short": {"exact": exact, "sentences": 40}, "dev": {"f1": f1},
                    "cpp": {"accuracy": accuracy}}
        for worse in (stats(39, 0.9, 0.95), stats(40, 0.7, 0.95), stats(40, 0.9, 0.89)):
            self.assertFalse(eligible(worse, stats()))
        self.assertTrue(eligible(stats(40, 0.82), stats()))
        self.assertGreater(rank(stats(40, 0.82)), rank(stats(40, 0.81, 0.91)))
        self.assertGreater(rank(stats(40, 0.8, 0.92)), rank(stats()))

    def test_frozen_model_hash_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "fixed").mkdir()
            data = path / "fixed" / "matrix.bin"
            data.write_bytes(b"model A")
            report = {"dictionary_sha256": {"fixed": {data.name: sha256(data)}}}
            (path / "report.json").write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(frozen(path, "fixed"), (path / "fixed", report))
            data.write_bytes(b"model B")
            with self.assertRaises(ValueError):
                frozen(path, "fixed")

    def test_prior_changes_only_the_tied_single_character_costs(self):
        old, new = make_csv(source_order=True), make_csv()
        self.assertEqual(old, make_csv(short=False))
        for x, y in zip(old, new, strict=True):
            self.assertEqual(x[:3] + x[4:], y[:3] + y[4:])
            if len(x[0]) > 1:
                self.assertEqual(x, y)
        for w in ("觀", "观"):
            for rows, reading in [(old, "guan4"), (new, "guan1")]:
                costs = {r[8]: int(r[3]) for r in rows if r[0] == w}
                self.assertEqual(costs[reading], -400)
                self.assertEqual(sorted(costs.values()), [-400, -399, -399])

    def test_case_alignment_ties_and_external_counts(self):
        self.assertFalse(reading_preferences(ROWS[:-2]))
        self.assertFalse(reading_preferences(ROWS + [("玄觀", "玄观", "xuan2 guan4", "temple/")]))
        self.assertFalse(reading_preferences(ROWS[:-2] + [
            ("觀音", "观音", "Guan1 yin1", "Guanyin/"),
            ("觀音", "观音", "guan1", "bad alignment/")]))
        winners = reading_preferences(ROWS, {"观": {"guan4": 20}})
        self.assertEqual(winners["觀"], ("觀", "观", "guan1"))
        self.assertEqual(winners["观"], ("觀", "观", "guan4"))

    def test_projection_rejects_missing_duplicate_or_already_tagged_rows(self):
        source = Source(ROWS)
        rows = make_csv()
        for invalid in (rows[:-1], [*rows, rows[0]], [[*rows[0][:4], "VERB", *rows[0][5:]], *rows[1:]]):
            with self.subTest(size=len(invalid)), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)
                alt = path / "alt.csv"
                with alt.open("w", encoding="utf-8", newline="") as f:
                    csv.writer(f).writerows(invalid)
                with self.assertRaises(ValueError):
                    write_seed(path, source, [], {}, alt)

    @unittest.skipUnless(shutil.which("mecab") and shutil.which("mecab-dict-index"),
                         "requires MeCab and its compiler")
    def test_lexical_priority_and_alternatives_in_mecab(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for name in ("char.def", "dicrc", "unk.def", "matrix.def"):
                shutil.copyfile(ROOT / name, path / name)
            with (path / "lex.csv").open("w", encoding="utf-8", newline="") as out:
                csv.writer(out, lineterminator="\n").writerows(make_csv())
            subprocess.run(["mecab-dict-index", "-f", "utf-8", "-t", "utf-8"],
                           cwd=tmp, capture_output=True, check=True)
            def parse(text, *args):
                return subprocess.run(["mecab", "-r", os.devnull, "-d", tmp, *args],
                                      input=text + "\n", encoding="utf-8", capture_output=True,
                                      check=True).stdout
            for w in ("觀", "观"):
                self.assertIn(",guan1,", parse(w))
                self.assertIn(",guan4,", parse(w, "-a"))
                self.assertIn(",Guan4,", parse(w, "-a"))
                self.assertIn(",dao4 guan4,", parse("道" + w))


class CPPTests(unittest.TestCase):
    def test_split_alignment_and_tone_numbers(self):
        self.assertEqual(marked("A▁女▁士", "nu:3"), ("A女士", 1, "nu:3"))
        for s, p in [("甲▁乙", "yi3"), ("甲▁乙丙▁", "yi3"), ("甲▁乙▁", "yi")]:
            with self.assertRaises(ValueError):
                marked(s, p)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "dev.sent").write_text("甲▁乙▁\n▁甲▁乙\n", encoding="utf-8")
            (path / "dev.lb").write_text("yi3\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                examples(path, "dev")

    def test_extract_keeps_positions_and_counts_unknowns_as_misses(self):
        text = "A 道观。"
        nodes = "A\t,,,,,A,A,\n道观\t,,,,Dao4 guan4,道觀,道观,temple\n。\t,,,,,。,。,\n"
        self.assertEqual(extract(text, 3, nodes), (("guan4", 2), [(0, 1), (2, 4), (4, 5)]))
        self.assertEqual(extract(text, 2, nodes)[0], ("dao4", 2))
        self.assertEqual(extract(text, 3, nodes.replace("Dao4 ", ""))[0], (None, 2))
        with self.assertRaises(ValueError):
            extract(text, 3, nodes.replace("道观", "道觀"))
        result = score([("观", 0, "guan1")], [(None, 1)], [("guan1", 1)])
        self.assertEqual((result["accuracy"], result["lost"], result["unaligned"]), (0, 1, 1))

    def test_count_copying_input_separately_from_script_changes(self):
        r = spelling_scores(["火车发"], ["火車發"], ["火車髮"])
        self.assertEqual((r["correct"], r["correct_changes"], r["changes"]), (2, 1, 2))
        with self.assertRaises(ValueError):
            spelling_scores(["火车"], ["火車站"], ["火車"])

    def test_recorded_comparison_for_the_bundled_snapshot(self):
        report = json.loads((ROOT / "corpus/results/polyphones.json").read_text(encoding="utf-8"))
        if sha256(ROOT / "cedict_ts.u8") != report["setup"]["source"]:
            self.skipTest("Published measurements are for an earlier CC-CEDICT snapshot")
        # The CPP experiment isolates reading priorities before training
        # segmentation corrections. Remove the latter's two context IDs.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plain.csv"
            with (ROOT / "cedict.csv").open(encoding="utf-8", newline="") as f, (
                    path.open("w", encoding="utf-8", newline="")) as out:
                writer = csv.writer(out, lineterminator="\n")
                for row in csv.reader(f):
                    writer.writerow([row[0], 0, 0, *row[3:]])
            self.assertEqual(sha256(path), report["setup"]["csv"]["lexicon"])
        for split in ("dev", "test"):
            for group in ("full", "disjoint"):
                modes = report[split][group]
                base = modes["source_order"]
                for r in modes.values():
                    self.assertEqual(r["targets"], base["targets"])
                    self.assertEqual(r["correct"]["multi"], base["correct"]["multi"])
                    self.assertEqual(r["correct"]["all"] - base["correct"]["all"],
                                     r["gained"] - r["lost"])

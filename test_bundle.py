import csv
import tempfile
import unittest
from pathlib import Path

from corpus.bundle import check_inputs, complete_answers, verify_csv
from corpus.prepare import sha256
from corpus.units import DIVISIONS, WHOLE
from pos.cache import pack
from pos.source import Source


class DictionaryAuditTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.source = Source([("蘋果", "苹果", "ping2 guo3", "apple/"),
                              ("丁", "丁", "Ding1", "surname Ding/")])
        self.keys = list(self.source.rows)
        answer = {"1": ["NOUN.COMMON"], "review": [], "details": [
            [1, "NOUN.COMMON", "FOOD", [], [], "GENERAL", "一种水果", "我吃~。", "~树", {"量词": "个"}]]}
        self.answers = self.path / "answers.jsonl"
        self.lines = [pack({"id": self.keys[0], "answer": answer}), pack({
            "id": self.keys[1], "answer": {"check": {"1": ["SURNAME", "PROPN.NAME.SURNAME"]},
                                            "review": [], "details": []}})]
        self.answers.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        self.records = complete_answers(self.source, self.answers)
        (self.path / "matrix.def").write_text("2 1\n0 0 0\n1 0 10\n", encoding="utf-8")
        self.rows = [[w, 0, 1, -1200, "NOUN", "COMMON", "*", "WORD", "ping2 guo3", "蘋果", "苹果", "apple/"]
                     for w in ("蘋果", "苹果")]
        self.rows.append(["丁", 0, 1, -400, "PROPN", "NAME", "SURNAME", "WORD",
                          "Ding1", "丁", "丁", "surname Ding/"])

    def check(self, rows):
        with (self.path / "cedict.csv").open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
        return verify_csv(self.path, self.source, self.records, [])

    def test_one_answer_per_reading_two_spellings_per_csv_pair(self):
        stats = self.check(self.rows)["csv"]
        self.assertEqual(stats["originals"], 2)
        self.assertEqual(stats["distinct_spellings"], 1)
        self.assertEqual(stats["identical_spelling"], 1)
        self.assertEqual(stats["spelling_rows"], 3)
        self.assertEqual(stats["with_pos"], 2)
        self.assertEqual(stats["tagged_rows"], 3)
        self.answers.write_text(self.lines[0] + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Missing 1 answers"):
            complete_answers(self.source, self.answers)

    def test_bad_reading_tag_context_loss_or_duplicate_fails(self):
        for field, change in [(1, 1), (2, 2), (3, -32769), (4, "VERB"), (8, "ping2 guo4"),
                              (9, "苹果"), (10, "蘋果"), (11, "fruit/")]:
            with self.subTest(field=field):
                row = list(self.rows[0])
                row[field] = change
                with self.assertRaises(ValueError):
                    self.check([row] + self.rows[1:])
        for bad in (self.rows[1:], self.rows + self.rows[:1], self.rows + [[]]):
            with self.assertRaises(ValueError):
                self.check(bad)

    def test_training_provenance_must_agree_before_packaging(self):
        sentences = {"sentences": 2, "tokens": 11, "punctuation_training": {"inputs": {"gsd": "ud"}}}
        calibration = {"scope": "all", "lexical_entries": 2, "annotations_sha256": "labels",
                       "answers_sha256": "answers", "training": {"1.0": sentences}}
        units = {"scope": "all", "source_sha256": "original", "answers_sha256": "answers",
                 "training_sha256": {"gsd": "ud"}, "whole_sha256": sha256(WHOLE),
                 "divisions_sha256": sha256(DIVISIONS)}
        report = {"lexicon": {"coverage": {"entries": 2}}, "source_sha256": "original",
                  "answers_sha256": "answers", "annotations_sha256": "labels", **sentences}
        check_inputs(calibration, units, report)
        for key in ("answers_sha256", "source_sha256", "annotations_sha256", "tokens", "sentences"):
            with self.assertRaises(ValueError):
                check_inputs(calibration, units, {**report, key: "changed"})
        for key in ("answers_sha256", "source_sha256", "training_sha256", "whole_sha256",
                    "divisions_sha256", "scope"):
            with self.assertRaises(ValueError):
                check_inputs(calibration, {**units, key: "changed"}, report)

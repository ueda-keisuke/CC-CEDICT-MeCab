import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from corpus.adapt import compare, examples


class AdditionalExamples(unittest.TestCase):
    def test_disjoint_files_and_exclusion_of_other_spelling(self):
        source = [(a, b, "", "") for a, b in (
            ("我", "我"), ("在", "在"), ("北京大學", "北京大学"), ("學習", "学习"),
            ("大", "大"), ("學", "学"), ("習", "习"), ("中文", "中文"), ("他", "他"))]
        with tempfile.TemporaryDirectory() as tmp:
            edits = Path(tmp) / "edits"
            checks = Path(tmp) / "checks"
            edits.write_text("我 在 北京大学 学习 中文\n", encoding="utf-8")
            checks.write_text("他 在 北京大學\n", encoding="utf-8")
            groups, rows, removed = examples(source, [edits], [checks])
            self.assertEqual(groups["北京大學"], groups["北京大学"])
            self.assertEqual(rows["check"], [["他", "在", "北京大學"]])
            self.assertGreaterEqual(removed, 2)
            for row in rows["development"]:
                self.assertNotIn("".join(row), ("我在北京大学学习中文", "我在北京大學學習中文"))
            checks.write_text("我 在 北京大學 學習 中文\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                examples(source, [edits], [checks])
            with self.assertRaises(ValueError):
                examples(source, [], [])

    def test_report_names_new_errors_as_well_as_successes(self):
        first, second = [["把", "門"], ["把手"]], [["把門"], ["把", "手"]]
        with patch("corpus.adapt.analyze", side_effect=[first, second]):
            r = compare("before", "after", {"check": [first[0], second[1]]})["check"]
        self.assertEqual(r["before"]["exact"], r["after"]["exact"])
        self.assertEqual(r["changes"]["with_losses"], 1)
        self.assertEqual(r["misses"], [{"expected": "把 門", "before": "把 門", "after": "把門"}])

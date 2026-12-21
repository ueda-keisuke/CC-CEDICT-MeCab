import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from corpus.punctuation import patterns, prefer_known_marks, supplement
from corpus.tags import measure, predict, tag_options
from corpus.teacher import write_corpus
from corpus.train import candidates, symbol_cost


class TagEvaluationTest(unittest.TestCase):
    def test_compare_spans_before_tags(self):
        gold = [[("看", "VERB"), ("吉他", "NOUN"), ("。", "PUNCT")],
                [("行", "VERB")], [("！", "PUNCT")]]
        output = [[("看", "VERB"), ("吉", "ADJ"), ("他", "PRON"), ("。", "UNK")],
                  [("行", "NOUN")], [("！", "PUNCT")]]
        options = {"看": {"VERB"}, "行": {"VERB", "NOUN"}, "！": {"PUNCT"}}
        stats = measure(gold, output, options)
        counts = stats["counts"]
        self.assertEqual(counts["gold"], 5)
        self.assertEqual(counts["predicted"], 6)
        self.assertEqual(counts["same_span"], 4)
        self.assertEqual(counts["same_span_and_tag"], 2)
        self.assertEqual(counts["tag_in_lexicon"], 3)
        self.assertEqual(counts["exact_segmentation"], 2)
        self.assertEqual(counts["exact_labeled"], 1)
        self.assertEqual(counts["gold_punctuation"], 2)
        self.assertEqual(counts["registered_punctuation"], 1)
        self.assertEqual(counts["correct_registered_punctuation"], 1)
        self.assertAlmostEqual(stats["segmentation_f1"], 8 / 11)
        self.assertAlmostEqual(stats["labeled_f1"], 4 / 11)
        self.assertEqual(stats["accuracy_on_aligned"], 0.5)
        self.assertAlmostEqual(stats["nonpunct_span_recall"], 2 / 3)
        self.assertAlmostEqual(stats["nonpunct_labeled_recall"], 1 / 3)
        only_punct = [[("。", "PUNCT")]]
        self.assertIsNone(measure(only_punct, only_punct, {})["nonpunct_labeled_recall"])
        self.assertEqual(stats["top_aligned_errors"][0]["prediction"], "UNK")

    def test_no_silent_drops(self):
        words = [[("甲", "X"), ("乙", "X")]]
        for actual in ([], [[("甲", "X")]], [[("甲乙", "X"), ("", "X")]]):
            with self.assertRaises(ValueError):
                measure(words, actual, {})
        with self.assertRaises(ValueError):
            measure([], [], {})
        no_tags = measure(words, [[("甲", "UNK"), ("乙", "*")]], {})
        self.assertEqual(no_tags["labeled_f1"], 0)
        self.assertIsNone(measure(words, [[("甲乙", "X")]], {})["accuracy_on_aligned"])

    @patch("corpus.tags.subprocess.run")
    def test_inspect_includes_unknowns_and_requires_complete_text(self, run):
        text = [[("是", "VERB"), ("！", "PUNCT")]]
        for partial in ("是\tVERB\nEOS\n", "是\tVERB\n！\tUNK\n", "EOS\nEOS\n"):
            run.return_value.stdout = partial
            with self.assertRaises(ValueError):
                list(predict(Path("dic"), text))
        run.return_value.stdout = "是\tVERB,MAIN,*\n！\tUNK,*,*\nEOS\n"
        self.assertEqual(list(predict(Path("dic"), text)), [[("是", "VERB"), ("！", "UNK")]])

    def test_only_tagged_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "cedict.csv").write_text(
                "行,0,0,1,NOUN\n行,0,0,2,VERB\n丁,0,0,1,*\n？,0,0,0,UNK\n", encoding="utf-8")
            self.assertEqual(tag_options(path), {"行": {"NOUN", "VERB"}})


class PunctuationTrainingTest(unittest.TestCase):
    def test_known_marks_precede_grouped_unknowns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "char.def"
            data = "DEFAULT 0 1 0\nSYMBOL  1 1 0\nNUMERIC 1 1 0\n0x0021 SYMBOL\n"
            path.write_text(data, encoding="utf-8")
            prefer_known_marks(path)
            self.assertEqual(path.read_text(encoding="utf-8"), data.replace("SYMBOL  1", "SYMBOL  0"))
            with self.assertRaisesRegex(ValueError, "SYMBOL"):
                prefer_known_marks(path)
        row = {"tokens": [{"w": w, "tag": "PUNCT"} for w in "！？。"]}
        self.assertEqual(candidates([row], {})[1], set("！？。"))
        self.assertEqual(candidates([dict(row, source="gsd-train-punctuation")], {})[1], set("！？。!?"))

    def test_adjacent_pairs_deduplicated_only_in_train(self):
        row = [(p, "PUNCT") for p in "」，；，！"]
        row.extend([("，", "X"), ("。", "PUNCT"), (",", "PUNCT"), ("……", "PUNCT")])
        single = [("·", "PUNCT")]
        self.assertEqual(patterns({"zhgsd/train1": row, "zhgsd/train2": row + single}),
                         sorted(["」，", "，；", "；，", "，！", "。"]))
        with self.assertRaisesRegex(ValueError, "training"):
            patterns({"zhgsd/dev1": row, "zhgsd/train2": row})
        self.assertEqual(supplement(None), ([], {}))

    def test_symbol_cost_requires_one_valid_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "unk.def"
            valid = "SYMBOL,0,0,-3025,*\n"
            path.write_text("SPACE,0,0,-200,*\n" + valid, encoding="utf-8")
            self.assertEqual(symbol_cost(path), -3025)
            for value in ("", "SYMBOL\n", valid * 2, "SYMBOL,0,0,34567,*\n"):
                path.write_text(value, encoding="utf-8")
                with self.assertRaises(ValueError):
                    symbol_cost(path)

    def test_training_rows_and_candidates_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            ud = Path(tmp) / "zh_gsd-ud-train.conllu"
            ud.write_text("# parallel_id = zhgsd/train1\n" + "".join(
                f"{i}\t{w}\t_\tPUNCT\t_\t_\t0\tpunct\t_\t_\n"
                for i, w in enumerate("），），", 1)), encoding="utf-8")
            extra, metadata = supplement([ud])
            second = Path(tmp) / "zh_gsdsimp-ud-train.conllu"
            second.write_bytes(ud.read_bytes())
            self.assertEqual(supplement([ud, second])[0], extra)
            with self.assertRaises(ValueError):
                supplement([ud, ud])
            second.write_text(ud.read_text(encoding="utf-8").replace("）\t_\tPUNCT", "）\t_\tSYM"),
                              encoding="utf-8")
            self.assertEqual(supplement([ud, second])[1]["punctuation_training"]["patterns"], ["，"])
            second.write_text(ud.read_text(encoding="utf-8").replace("train1", "train2"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Mismatched"):
                supplement([ud, second])
            self.assertEqual(metadata["punctuation_training"]["patterns"], ["），"])
            self.assertEqual(candidates(extra, {})[1], {"）", "，"})
            path = Path(tmp) / "train.txt"
            write_corpus(path, extra)
            self.assertEqual(path.read_text(encoding="utf-8").splitlines(),
                             ["）\tPUNCT,*,*,WORD,*,）,）,*", "，\tPUNCT,*,*,WORD,*,，,，,*", "EOS"])

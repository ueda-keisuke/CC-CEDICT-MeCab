import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from corpus.correct import spellings
from corpus.units import mismatches, observations, rewrite, select, state_names, whole_words
from pos.source import Source


class WordUnitTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            ("耳聞目睹", "耳闻目睹", "er3 wen2 mu4 du3", "to witness personally/"),
            ("馬來西亞", "马来西亚", "Ma3 lai2 xi1 ya4", "Malaysia/"),
            ("馬來", "马来", "Ma3 lai2", "Malaya/"),
            ("西亞", "西亚", "Xi1 Ya4", "Southwest Asia/"),
            ("大氣層", "大气层", "da4 qi4 ceng2", "atmosphere/"),
            ("大氣", "大气", "da4 qi4", "atmosphere/"),
            ("層", "层", "ceng2", "layer/"),
            ("浙江省", "浙江省", "Zhe4 jiang1 Sheng3", "Zhejiang Province/"),
            ("雷州半島", "雷州半岛", "Lei2 zhou1 Ban4 dao3", "Leizhou Peninsula/"),
            ("雷州", "雷州", "Lei2 zhou1", "Leizhou/"),
            ("半島", "半岛", "ban4 dao3", "peninsula/"),
        ]
        self.source = Source(self.rows)
        self.groups = spellings(self.rows)
        self.keys = list(self.source.rows)

        def proposal(cuts, original, tag, form="WORD"):
            return {"pos": {"analyses": [{"tag": tag, "form": form}], "review": []},
                    "segmentation": {"cuts": cuts, "rule_cuts": original, "blocked": form == "IDIOM"}}

        self.records = {
            self.keys[0]: proposal([2], [2], "VERB.MAIN", "IDIOM"),
            self.keys[1]: proposal([], [2], "PROPN.NAME.PLACE"),
            self.keys[4]: proposal([2], [], "NOUN.COMMON"),
            self.keys[7]: proposal([], [2], "PROPN.NAME.PLACE"),
            self.keys[8]: proposal([], [2], "PROPN.NAME.PLACE"),
        }
        self.views = [{"zhgsd/train1": [(w, "NOUN") for w in words]}
                      for words in (["大氣", "層"], ["大气", "层"])]

    def selection(self):
        return select(self.source, self.records, self.views, self.groups)

    def test_protect_idiom_despite_cut_and_do_not_join_province_suffix(self):
        self.assertEqual(self.selection(), {self.keys[0]: ("idiom", ()), self.keys[1]: ("name", ()),
                                            self.keys[4]: ("split", (2,))})
        self.records[self.keys[0]]["pos"]["review"] = ["UNCERTAIN"]
        self.assertNotIn(self.keys[0], self.selection())

    def test_capitalizing_an_ordinary_geographic_component_does_not_force_a_join(self):
        self.assertNotIn(self.keys[8], self.selection())
        self.assertIn(self.keys[1], self.selection())
        self.source.ids["西亞", "西亚", "xi1 ya4"] = "additional-reading"
        self.assertNotIn(self.keys[1], self.selection())

    def test_only_an_idiom_reference_can_override_a_missing_direct_analysis(self):
        key = self.keys[0]
        self.records[key]["pos"]["analyses"] = []
        with patch("corpus.units.supported_reference") as support:
            support.return_value = {"tag": "VERB.MAIN", "form": "WORD"}
            self.assertNotIn(key, self.selection())
            support.return_value = {"tag": "VERB.MAIN", "form": "IDIOM"}
            self.assertEqual(self.selection()[key], ("idiom", ()))
            self.records[key]["pos"]["review"] = ["UNCERTAIN"]
            self.assertNotIn(key, self.selection())

    def test_one_observation_per_pair_and_reject_conflicting_or_unaligned_boundaries(self):
        word = ("大氣層", "大气层")
        self.assertEqual(observations(self.views, {word})[word], {(2,): 1})
        for view, w in zip(self.views, word):
            view["zhgsd/train2"] = [(w, "NOUN")]
        self.assertNotIn(self.keys[4], self.selection())
        self.views[1]["zhgsd/train1"][0] = ("大气", "ADJ")
        self.assertNotIn(self.keys[4], self.selection())
        for view in self.views:
            view["zhgsd/dev1"] = []
        with self.assertRaises(ValueError):
            self.selection()

    def test_whole_word_corrections_are_reciprocal_and_never_double_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "words.txt"
            for w in ("耳聞目睹", "耳闻目睹"):
                path.write_text(w + "\n", encoding="utf-8")
                self.assertEqual(whole_words(self.source, self.groups, path),
                                 {self.keys[0]: ("whole", ())})
            for text in ("耳聞 目睹", "耳聞目睹\n耳闻目睹", "耳聞目睹\n耳聞目睹", "未知語", "雷州"):
                path.write_text(text + "\n", encoding="utf-8")
                with self.assertRaises(ValueError):
                    whole_words(self.source, self.groups, path)
            path.write_text("耳聞目睹\n", encoding="utf-8")
            for rival in (("耳聞目睹", "耳闻目睹", "er3 wen2 mu4 du4", "other reading/"),
                          ("耳聞目覩", "耳闻目睹", "er3 wen2 mu4 du3", "other spelling/")):
                rows = [*self.rows, rival]
                with self.assertRaises(ValueError):
                    whole_words(Source(rows), spellings(rows), path)

    def test_reviewed_state_needs_exact_stem_and_attested_suffix(self):
        rows = [("佛羅里達州", "佛罗里达州", "Fo2 luo2 li3 da2 Zhou1", "Florida/"),
                ("佛羅里達", "佛罗里达", "Fo2 luo2 li3 da2", "Florida/"),
                ("州", "州", "zhou1", "state/")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "states.txt"

            def verify(text, data=rows):
                path.write_text(text + "\n", encoding="utf-8")
                return state_names(Source(data), spellings(data), path)

            expected = {next(iter(Source(rows).rows)): ("state", (4,))}
            for form in ("佛羅里達 州", "佛罗里达 州"):
                self.assertEqual(verify(form), expected)
            for invalid in ("佛羅里達州", "佛羅 里達州", "佛羅里達 州\n佛罗里达 州", "蘇 州"):
                with self.assertRaises(ValueError):
                    verify(invalid)
            other = ("佛羅里達", "佛罗里达", "fo2 luo2 li3 da2", "other/")
            for missing in (rows[:2], [rows[0], other, rows[2]]):
                with self.assertRaises(ValueError):
                    verify("佛羅里達 州", missing)

    def test_both_spellings_must_decode_and_receive_identical_delta(self):
        key = self.keys[4]
        with patch("corpus.units.analyze", return_value=[["大氣", "層"], ["大气层"]]):
            self.assertEqual(mismatches("dic", self.source, {key: ("split", (2,))}), {key})
        rows = [[w, 2, 3, -1700, "NOUN", "COMMON", "*", "WORD", pin, a, b, gloss]
                for a, b, pin, gloss in self.rows[4:6] for w in (a, b)]
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            with (d / "source.csv").open("w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows(rows)
            rewrite(d / "source.csv", d / "out.csv", self.source, {key: 323})
            with (d / "out.csv").open(encoding="utf-8", newline="") as f:
                self.assertEqual([int(row[3]) for row in csv.reader(f)], [-1377, -1377, -1700, -1700])
            with self.assertRaises(ValueError):
                rewrite(d / "source.csv", d / "bad.csv", self.source, {self.keys[0]: 1})
            with self.assertRaises(ValueError):
                rewrite(d / "source.csv", d / "overflow.csv", self.source, {key: -32768})

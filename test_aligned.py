import unittest

from corpus.aligned import choices, fragments
from corpus.calibrate import eligible, log_penalties, rank
from pos.annotation import features
from pos.source import Source


class AlignedSupervisionTest(unittest.TestCase):
    def setUp(self):
        self.source = Source([
            ("銀行", "银行", "yin2 hang2", "bank/"),
            ("行", "行", "hang2", "line/"),
            ("行", "行", "xing2", "walk/"),
            ("研究", "研究", "yan2 jiu1", "to study/a study/"),
            ("他", "他", "ta1", "he/"),
        ])
        self.k = list(self.source.rows)
        noun = features("NOUN.COMMON", "WORD")
        verb = features("VERB.MAIN", "WORD")
        self.options = choices(self.source, {self.k[0]: {noun}, self.k[1]: {noun},
                                            self.k[2]: {verb}, self.k[3]: {verb, noun},
                                            self.k[4]: {features("PRON.PERSONAL", "WORD")}})
        self.left = [("他", "PRON"), ("研究", "VERB"), ("銀行", "NOUN", "NN", "yínxíng"),
                     ("。", "PUNCT")]
        self.right = [("他", "PRON"), ("研究", "VERB"), ("银行", "NOUN"), ("。", "PUNCT")]

    def test_match_pair_and_major_tag_without_using_ud_reading(self):
        views = [{"zhgsd/train1": s, "zhgsd/train2": s} for s in (self.left, self.right)]
        rows, stats = fragments(views, self.options, {"。"}, str)
        self.assertEqual(stats["aligned"]["excluded_families"], 1)
        self.assertEqual(len(rows), 1)
        tokens = rows[0]["tokens"]
        self.assertEqual([r["tag"] for r in tokens], ["PRON.PERSONAL", "VERB.MAIN", "NOUN.COMMON", "PUNCT"])
        self.assertEqual(tokens[2]["pinyin"], "yin2 hang2")
        self.assertEqual(tokens[2]["simplified"], "银行")
        self.assertEqual(fragments(views, self.options, {"。"}, str, {"他研究银行。"})[0], [])

    def test_ambiguity_unknown_and_disputed_tags_break_runs(self):
        self.options["行", "行", "VERB"].add((self.k[1], "hang2", "VERB.MAIN", "WORD"))
        end = [("行", "VERB"), ("他", "PRON"), ("12", "NUM"), ("研究", "VERB")]
        a = self.left + end + [("他", "PRON")]
        b = self.right + end + [("他", "NOUN")]
        views = [{"zhgsd/train1": s} for s in (a, b)]
        rows, stats = fragments(views, self.options, {"。"}, str)
        self.assertEqual(stats["digit_upos"], {"NUM": 1})
        self.assertEqual(stats["aligned"]["disagreement"], 1)
        self.assertEqual(stats["aligned"]["ambiguous"], 1)
        self.assertEqual(stats["aligned"]["missing"], 1)
        self.assertEqual([len(r["tokens"]) for r in rows], [4])
        for other in [{"zhgsd/test1": a}, {"zhgsd/train1": b[:-1]}]:
            with self.assertRaises(ValueError):
                fragments((views[0], other), self.options, {"。"}, str)

    def test_counts_do_not_transfer_to_another_written_form(self):
        rows = [("觀", "观", "guan1", "view/"), ("觀", "观", "guan4", "temple/")]
        one = [("道观", 1, "guan4")]
        self.assertFalse(log_penalties(rows, one))
        actual = log_penalties(rows, one * 2)
        self.assertEqual(actual["观", "觀", "观", "guan4"], 0)
        self.assertGreater(actual["观", "觀", "观", "guan1"], 0)
        self.assertFalse(any(k[0] == "觀" for k in actual))
        self.assertEqual(actual, log_penalties(rows, one * 2 + [("观", 0, "wrong")]))

    def test_joint_selection_never_rewards_a_lost_short_example(self):
        def score(seg, tag, reading, short=40):
            return {"dev": {"f1": seg}, "cpp": {"accuracy": reading}, "labeled_f1": tag,
                    "short": {"sentences": 40, "exact": short}}

        seed = score(0.81, 0.65, 0.92)
        self.assertFalse(eligible(score(0.82, 0.66, 0.94, 39), seed))
        self.assertFalse(eligible(score(0.82, 0.64, 0.94), seed))
        self.assertTrue(eligible(score(0.82, 0.66, 0.94), seed))
        self.assertGreater(rank(score(0.82, 0.68, 0.95)), rank(score(0.821, 0.67, 0.92)))

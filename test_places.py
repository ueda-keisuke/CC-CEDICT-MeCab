import unittest

from corpus.correct import spellings
from corpus.places import examples, select
from corpus.prepare import script_tools
from pos.source import Source


class OverlappingPlaceTest(unittest.TestCase):
    def setUp(self):
        self.rows = [
            ("倉山區", "仓山区", "Cang1 shan1 Qu1", "Cangshan, district of Fuzhou/"),
            ("倉山", "仓山", "Cang1 shan1", "see 倉山區|仓山区[Cang1 shan1 Qu1]/"),
            ("區", "区", "qu1", "district/"),
            ("山區", "山区", "shan1 qu1", "mountain area/"),
            ("倉", "仓", "cang1", "storehouse/"),
        ]
        self.record = {"segmentation": {"blocked": False, "cuts": [2], "rule_cuts": [2]},
                       "pos": {"analyses": [{"tag": "PROPN.NAME.PLACE"}], "review": []}}

    def keys(self, excluded=()):
        source = Source(self.rows)
        _, family = script_tools(self.rows)
        data = {next(iter(source.rows)): self.record}
        return list(select(source, data, spellings(self.rows), family, {family(w) for w in excluded}))

    def test_mine_once_but_score_both_spellings(self):
        keys = self.keys()
        self.assertEqual(len(keys), 1)
        self.assertEqual(list(examples(Source(self.rows), keys)), [["倉山", "區"], ["仓山", "区"]])
        self.assertEqual(self.keys(["仓山区"]), [])
        self.rows.pop(3)
        self.assertEqual(self.keys(), [])

    def test_name_requires_literal_reference_and_the_same_root_reading(self):
        self.rows[1] = (*self.rows[1][:3], "Cangshan/")
        self.assertEqual(self.keys(), [])
        self.rows[1] = ("倉山", "仓山", "cang1 shan1", "see 倉山區|仓山区[Cang1 shan1 Qu1]/")
        self.assertEqual(self.keys(), [])

    def test_do_not_force_a_boundary_on_conflicting_evidence(self):
        self.record["segmentation"]["cuts"] = [1]
        self.assertEqual(self.keys(), [])
        self.record["segmentation"]["cuts"] = [2]
        self.record["pos"]["review"] = ["UNCERTAIN"]
        self.assertEqual(self.keys(), [])
        self.record["pos"]["review"] = []
        self.rows.append(("蒼山", "仓山", "Cang1 shan1", "another spelling/"))
        self.assertEqual(self.keys(), [])

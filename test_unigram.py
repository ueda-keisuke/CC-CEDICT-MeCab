import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from corpus.correct import learn
from corpus.prepare import sha256
from corpus.train import ROOT
from corpus.unigram import CORRECTIONS, apply, penalties, training, windows


class WordCostTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_known_run_cannot_cross_unknown_or_punctuation(self):
        groups = {"你", "先", "我", "來", "学校", "A", "，"}
        data = [["你", "先", "走", "我", "來", "A", "学校", "，", "你"]]
        self.assertEqual(list(windows(data, groups)), [["你", "先"], ["我", "來"], ["学校"]])
        dev = self.dir / "dev.conllu"
        dev.write_text("# parallel_id = zhgsd/dev1\n1\t我\t我\tPRON\t_\t_\t0\troot\t_\t_\n",
                       encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "training split"):
            training([], {}, None, dev)

    def test_reciprocal_pairs_fixed_terms_and_sign(self):
        labels = {"W1": ("這種", "这种"), "W2": ("成為", "成为"), "W3": ("大学", "大學"),
                  "W4": ("研究生",), "W5": ("我",)}
        table = self.dir / "words.csv"
        table.write_text("這種,0,0,110,W1\n这种,0,0,110,W1\n成為,0,0,110,W2\n"
                         "大学,0,0,-10,W3\n研究生,0,0,110,W4\n我,0,0,110,W5\n", encoding="utf-8")
        self.assertEqual(penalties(self.dir, labels, {"成为"}, 0.6), {"这种": 66, "這種": 66})
        for factor in (0, 1.1, float("nan")):
            with self.assertRaises(ValueError):
                penalties(self.dir, labels, set(), factor)
        with table.open("a", encoding="utf-8") as f:
            f.write("這種,0,0,130,W1\n")
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            penalties(self.dir, labels, set(), 0.6)

    def test_cost_delta_is_shared_by_readings_and_source_checked(self):
        base = self.dir / "base.csv"
        base.write_text("中的,2,2,-1000,*,*,*,*,zhong4 di4,中的,中的,to hit/\n"
                        "中的,2,2,-999,*,*,*,*,zhong1 de5,中的,中的,something else/\n",
                        encoding="utf-8")
        path = self.dir / "costs.json"
        model = {"version": 1, "base_sha256": sha256(base), "source_sha256": sha256(ROOT / "cedict_ts.u8"),
                 "penalties": {"中的": 560}, "surfaces": 1}
        path.write_text(json.dumps(model), encoding="utf-8")
        out = self.dir / "prior.csv"
        self.assertEqual(apply(path, out, base)["changed_rows"], 2)
        with out.open(encoding="utf-8") as f:
            one, two = csv.reader(f)
        self.assertEqual(one[1:4], ["0", "0", "-440"])
        self.assertEqual(two[1:4], ["0", "0", "-439"])
        self.assertEqual([one[8], two[8]], ["zhong4 di4", "zhong1 de5"])
        for patch in [{"penalties": {"我": 100}}, {"penalties": {"没有": 20}},
                      {"penalties": {"中的": True}}, {"base_sha256": ""}]:
            path.write_text(json.dumps({**model, **patch}), encoding="utf-8")
            with self.assertRaises(ValueError):
                apply(path, self.dir / "invalid.csv", base)
            self.assertFalse((self.dir / "invalid.csv").exists())

    def test_published_penalties_match_training_and_protect_compounds(self):
        model = ROOT / "corpus/corrections/splits.json"
        data = json.loads(model.read_text(encoding="utf-8"))
        self.assertEqual(data["corrections"], {p.name: sha256(p) for p in CORRECTIONS})
        self.assertEqual(data["surfaces"], len(data["penalties"]))
        self.assertTrue(data["penalties"]["中的"] > 0)
        self.assertEqual(data["training"]["corrections"]["distinct"], 488)
        for w in ["圖書館", "人民", "研究生", "中医", "中醫", "路口", "美元", "因此", "一語中的",
                  "起來", "過來", "這裡", "这里"]:
            self.assertNotIn(w, data["penalties"])

    @unittest.skipUnless(all(shutil.which(t) for t in ("mecab-cost-train", "mecab-dict-gen",
                                                       "mecab-dict-index")), "requires MeCab training tools")
    def test_learn_only_surface_costs(self):
        groups = {w: (w,) for w in ("你", "好", "你好", "嗎")}
        result, labels = learn(self.dir / "trial", [["你", "好", "嗎"]], groups, 1.0, unigram=True)
        changes = penalties(result, labels, set(), 0.6)
        self.assertEqual(set(changes), {"你好"})
        self.assertGreater(changes["你好"], 0)

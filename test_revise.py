import copy
import tempfile
import unittest
from pathlib import Path

from corpus.revise import examples, label, load, revise
from corpus.teacher import write_corpus
from pos.source import Source


class ReviewedTeacherTest(unittest.TestCase):
    def setUp(self):
        source = self.source = Source([
            ("得", "得", "de2", "to obtain/"),
            ("得", "得", "de5", "structural particle/"),
            ("救", "救", "jiu4", "to save/"),
            ("得救", "得救", "de2 jiu4", "to be saved/"),
            ("見", "见", "jian4", "to see/"),
        ])
        tokens = [dict(entry=source.ids[w, w, p], w=w, traditional=w, simplified=w,
                       pinyin=p, start=i, tag=tag, form="WORD")
                  for i, (w, p, tag) in enumerate([("得", "de2", "AUX.MODAL"), ("救", "jiu4", "VERB.MAIN")])]
        self.row = dict(split="train", id="a", text="得救", issues=[], tokens=tokens)
        self.other = dict(self.row, id="b")
        self.original = [label(t) for t in tokens]
        self.after = "得救|得救|de2 jiu4|VERB.MAIN"
        self.changes = {"a": {0: (self.original, self.after)}}

    def test_merge_one_occurrence_and_keep_teacher_intact(self):
        original = copy.deepcopy(self.row)
        (changed, identical), counts = revise([self.row, self.other], self.changes, self.source)
        self.assertEqual(self.row, original)
        self.assertEqual(self.other, identical)
        self.assertEqual(counts, {"edits": 1, "joined": 1, "changed_sentences": 1})
        new, = changed["tokens"]
        self.assertEqual((new["w"], new["start"], label(new)), ("得救", 0, self.after))
        self.assertEqual(new["entry"], self.source.ids["得救", "得救", "de2 jiu4"])

    def test_exact_anchors_and_reading_update(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "review.tsv"
            head = "locations\tbefore\tafter\n"
            body = f"a@0 b@0\t{self.original[0]}\t得|得|de5|PART.STRUCT.COMP\n"
            path.write_text(head + body, encoding="utf-8")
            rows, counts = revise([self.row, self.other], load(path), self.source)
            self.assertEqual((counts["tag"], counts["reading"]), (2, 2))
            for row in rows:
                self.assertEqual(row["tokens"][0]["entry"], self.source.ids["得", "得", "de5"])
            for data in [body, head, head + body * 2, head + body.replace("@0", "@-1")]:
                path.write_text(data, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load(path)

    def test_reject_stale_or_incompatible_corrections(self):
        for bad in [{"split": "diagnostic"}, {"id": "b"}, {"issues": ["oov"]}]:
            with self.assertRaises(ValueError):
                revise([{**self.row, **bad}], self.changes, self.source)
        for target in ["得|得|bad|VERB.MAIN", "見|见|jian4|VERB.MAIN", "得|得|de2|ADJ.QUAL/SEP"]:
            with self.assertRaises(ValueError):
                revise([self.row], {"a": {0: (self.original[:1], target)}}, self.source)
        for edits in [{1: (self.original[:1], self.after)},
                      {0: (self.original, self.after), 1: (self.original[1:], self.after)}]:
            with self.assertRaises(ValueError):
                revise([self.row], {"a": edits}, self.source)

    def test_authored_mecab_examples_round_trip_and_validate_both_scripts(self):
        trad = {"zhgsd/train001": [("見", "VERB")]}
        simp = {"zhgsd/train001": [("见", "VERB")]}
        raw = "见\tVERB,MAIN,*,WORD,jian4,見,见,*\n。\tPUNCT,*,*,WORD,*,。,。,*\nEOS\n"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "extra.mecab"
            path.write_text(raw, encoding="utf-8")
            row, = examples(path, self.source, (trad, simp))
            self.assertEqual((row["text"], row["script"]), ("见。", "hans"))
            self.assertEqual(row["tokens"][0]["entry"], self.source.ids["見", "见", "jian4"])
            write_corpus(path.with_suffix(".out"), [row])
            self.assertEqual(path.with_suffix(".out").read_text(encoding="utf-8"), raw)
            with self.assertRaises(ValueError):
                examples(path, self.source, (trad, {"zhgsd/test001": []}))
            for bad in ("", "EOS\n", raw[:-4], raw + raw.replace("见\t", "見\t"),
                        raw.replace("見,见", "见,见"), raw.replace("jian4", "jian3"),
                        raw.replace("MAIN,*", "*,MAIN"), raw.replace("WORD", "IDIOM"),
                        raw.replace("。", "得"), raw.replace("*,。,。", "*,，,，")):
                path.write_text(bad, encoding="utf-8")
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    examples(path, self.source, (trad, simp))

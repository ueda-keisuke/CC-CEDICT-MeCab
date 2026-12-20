import argparse
import bz2
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from corpus.prepare import pair_stats, script_tools, select
from corpus.grammar import lattice
from corpus.teacher import TAGS, Lexicon, annotate, report, write_corpus
from pos.cache import Cache

SOURCE = [
    ("手", "手", "shou3", "hand/"),
    ("髮", "发", "fa4", "hair/"),
    ("發", "发", "fa1", "to send/"),
    ("行", "行", "xing2", "to walk/"),
    ("行", "行", "hang2", "row/"),
    ("復", "复", "fu4", "to return/"),
    ("複", "复", "fu4", "complex/"),
]
ROW = {"id": "1", "family": "abc", "text": "发。", "script": "hans", "split": "train",
       "attribution": {"author": "example"}}
SENTENCE = {"words": [{"w": "发", "t": "NOUN.COMMON", "r": "fa4"},
                      {"w": "。", "t": "PUNCT", "r": ""}]}


class CacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.args = argparse.Namespace(limit=1, socket="socket", model="model", retry_failed=False,
                                       cache=Path(tmp.name) / "answers.sqlite")
        self.rpc = patch("pos.cache.ask").start()
        self.addCleanup(patch.stopall)
        self.rpc.return_value = (json.dumps(SENTENCE), "stop", {"prompt_tokens": 1, "completion_tokens": 2})
        self.lex = Lexicon(SOURCE)

    def cache(self):
        return Cache(self.args, "task", "system", 100)

    def test_budget_replay_and_training(self):
        with self.cache() as c:
            rows = list(annotate([ROW, {**ROW, "family": "def", "id": "2"}], c, self.lex))
            self.assertEqual(rows[1]["issues"], ["pending"])
            self.assertEqual(report(rows)["training"]["complete"], 1)
        self.args.limit = 0
        self.args.model = self.args.socket = None
        with self.cache() as c:
            self.assertEqual(next(annotate([ROW], c, self.lex)), rows[0])
            self.assertEqual(c.stats["reused"], 1)
            with self.assertRaisesRegex(ValueError, "changed"):
                list(annotate([{**ROW, "text": "發。"}], c, self.lex))
        self.rpc.assert_called_once()
        file = self.args.cache.parent / "train"
        write_corpus(file, rows[:1])
        self.assertEqual(file.read_text(encoding="utf-8"),
                         "发\tNOUN,COMMON,*,WORD,fa4,髮,发,*\n。\tPUNCT,*,*,WORD,*,。,。,*\nEOS\n")
        self.args.model = "different-model"
        with self.assertRaisesRegex(ValueError, "configuration"):
            self.cache()

    def test_bad_and_interrupted_calls_need_explicit_retry(self):
        good = self.rpc.return_value
        self.rpc.return_value = ('{"words":[],"words":[]}', "stop", good[2])
        with self.cache() as c:
            self.assertIn("Duplicate JSON", next(annotate([ROW], c, self.lex))["issues"][0])
        with self.cache() as c:
            self.assertTrue(next(annotate([ROW], c, self.lex))["issues"])
        self.rpc.assert_called_once()
        self.args.retry_failed = True
        self.rpc.return_value = good[0], "length", good[2]
        with self.cache() as c:
            self.assertTrue(next(annotate([ROW], c, self.lex))["issues"])
        self.rpc.side_effect = OSError("server stopped")
        with self.cache() as c, self.assertRaises(OSError):
            list(annotate([ROW], c, self.lex))
        self.rpc.side_effect = None
        self.rpc.return_value = good
        with self.cache() as c:
            self.assertFalse(next(annotate([ROW], c, self.lex))["issues"])
            self.assertEqual(c.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 4)

    def test_no_holdout_or_double_counting(self):
        with self.cache() as c:
            with self.assertRaises(ValueError):
                list(annotate([{**ROW, "split": "holdout"}], c, self.lex))
            self.rpc.assert_not_called()
            with self.assertRaises(ValueError):
                list(annotate([ROW, {**ROW, "id": "2"}], c, self.lex))
            self.rpc.assert_called_once()


class SentenceTests(unittest.TestCase):
    def test_grammar_paths_preserve_order_and_bind_readings(self):
        grammar = lattice("手发。", Lexicon(SOURCE), TAGS)
        rules = dict(line.split(" ::= ", 1) for line in grammar.splitlines())
        self.assertNotIn(":SEP", rules["one"])
        self.assertIn(":SEP", rules["multi"])
        self.assertNotIn("fa4", rules["s0"])
        self.assertIn("fa4", rules["s1"])
        self.assertIn("fa1", rules["s1"])
        self.assertTrue(rules["s1"].endswith(" s2"))
        self.assertIn("PUNCT", rules["s2"])
        self.assertNotIn("PUNCT", rules["multi"])
        self.assertNotIn("s3", rules)
        with self.assertRaises(ValueError):
            lattice('a"', Lexicon(SOURCE), TAGS)

    def test_surface_and_reading(self):
        lex = Lexicon(SOURCE)
        options = lex.request("手复。")[0]["readings"]
        self.assertEqual(options, {"复": ["fu4|復|复", "fu4|複|复"]})
        with self.assertRaisesRegex(ValueError, "mismatch"):
            lex.decode("髮。", SENTENCE)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            lex.decode("发。手", SENTENCE)
        with self.assertRaisesRegex(ValueError, "Punctuation"):
            lex.decode("发。", {"words": [{"w": "发。", "t": "NOUN.COMMON", "r": ""}]})
        for text, pin, reason in [("复", "fu4", "wrong_choice"), ("行", "", "unresolved"),
                                  ("中", "", "oov"), ("手", "", "impossible_form")]:
            label = "VERB.MAIN:SEP" if text == "手" else "NOUN.COMMON"
            answer = {"words": [{"w": text, "r": pin, "t": label}]}
            self.assertEqual(lex.decode(text, answer)[0]["issue"], reason)

    def test_parallel_counts_and_families(self):
        a = {"1": [("發", "VERB"), ("行", "VERB")]}
        b = {"1": [("发", "VERB"), ("行", "NOUN")]}
        stats = pair_stats(a, b, SOURCE)
        self.assertEqual((stats["families"], stats["unique"], stats["upos_disagreements"]), (1, 1, 1))
        with self.assertRaises(ValueError):
            pair_stats(a, {}, SOURCE)
        identify, family = script_tools(SOURCE)
        self.assertEqual(identify("行"), "shared")
        self.assertEqual(identify("發发"), "mixed")
        self.assertEqual(family("手髮！"), family("手发。"))
        self.assertEqual(family("復行"), family("複行"))

    def test_select_attribution_and_deduplication(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.bz2"
            with bz2.open(path, "wt", encoding="utf-8") as out:
                for i, sentence in enumerate(["手手手手手。", "手手手手發！", "手手手手发。",
                                              "手手手发手。", "手手發手手。", "手手手手行。"]):
                    print(i, "cmn", sentence, "author", "d", "d", sep="\t", file=out)
            rows, counts = select(path, SOURCE, ["手手手手行！"], 1, 0)
            self.assertEqual(counts["eligible_families"], 4)
            self.assertEqual(counts["blocked"], 1)
            self.assertEqual({r["script"] for r in rows}, {"hans", "hant", "shared"})
            self.assertTrue(all(r["attribution"]["author"] == "author" for r in rows))


class EvidenceTests(unittest.TestCase):
    def test_aligned_views_count_once_without_guessing_readings(self):
        from corpus.evidence import count, hints
        a = {"zhgsd/train1": [("發", "VERB", "", "", "0", "root"),
                              ("行", "NOUN", "", "", "1", "obj"),
                              ("手", "VERB", "", "", "1", "xcomp")]}
        b = {"zhgsd/train1": [("发", "VERB"), ("行", "NOUN"), ("手", "NOUN")]}
        t = Lexicon(SOURCE).decode(ROW["text"], SENTENCE)
        train = {**ROW, "tokens": t, "issues": []}
        rows, stats = count(SOURCE, [train, {"split": "diagnostic"}], a, b)
        self.assertEqual(stats["assigned_gsd"], 1)
        self.assertEqual(stats["unassigned_gsd"], 2)
        self.assertEqual(stats["assigned_teacher"], 1)
        self.assertEqual(len(rows), 2)  # 發 vs 髮
        self.assertEqual(next(r["gsd_complements"] for r in rows if "gsd_upos" in r), {"obj+xcomp": 1})
        self.assertTrue(all(not hints(row) for row in rows))
        self.assertEqual(hints({"gsd_upos": {"NOUN": 1, "VERB": 5}}), {"gsd_upos": {"VERB": 5}})
        with self.assertRaises(ValueError):
            count(SOURCE, [train, train], a, b)
        with self.assertRaises(ValueError):
            count(SOURCE, [{**train, "split": "holdout"}], a, b)
        t[0]["pinyin"] = "fa1"
        with self.assertRaises(ValueError):
            count(SOURCE, [train], a, b)

    def test_classifier_via_numeral(self):
        from corpus.evidence import syntax
        words = [("一", "NUM", "", "", "3", "nummod"), ("把", "NOUN", "", "", "1", "clf"),
                 ("傘", "NOUN", "", "", "0", "root")]
        self.assertEqual(syntax(words)[1][3], ["把"])


class TrainingTests(unittest.TestCase):
    def test_unlicensed_readings_go_to_review(self):
        from corpus.screen import review_queue, screen
        from pos.source import Source
        s = Source([("也", "也", "Ye3", "surname Ye/"), ("也", "也", "ye3", "also/")])
        words = {"words": [{"w": "也", "t": "ADV.GENERAL", "r": "Ye3"}]}
        t = Lexicon(list(s.rows.values())).decode("也", words)
        rows = list(screen([{**ROW, "tokens": t, "text": "也", "issues": []}], s))
        self.assertEqual(rows[0]["issues"], ["gloss_conflict"])
        self.assertEqual(next(review_queue(rows))["contexts"], [{"id": "1", "offset": 0}])
        self.assertEqual(t[0]["pinyin"], "Ye3")
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ValueError):
            write_corpus(Path(directory) / "corpus", rows)

    def test_train_measured_costs_with_real_mecab(self):
        import csv
        import shutil
        from corpus.evaluate import mix
        from corpus.prepare import write_rows
        from corpus.train import ROOT, train
        from pos.segments import analyze
        from pos.source import Source

        for tool in ("mecab", "mecab-cost-train", "mecab-dict-gen", "mecab-dict-index"):
            if not shutil.which(tool):
                self.skipTest("MeCab training and compilation tools are required")
        rows = [("發", "发", "fa1", "to issue, send/"), ("髮", "发", "fa4", "hair/")]
        s = Source(rows)
        lex = Lexicon(rows)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("dicrc", "unk.def", "matrix.def", "char.def"):
                shutil.copyfile(ROOT / name, folder / name)
            with (folder / "cedict.csv").open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f, lineterminator="\n")
                for trad, simp, pin, gloss in rows:
                    for w in (trad, simp):
                        writer.writerow([w, 0, 0, -400, "*", "*", "*", "*", pin, trad, simp, gloss])
            tokens = lex.decode("发。", SENTENCE)
            annotations = folder / "rows.jsonl"
            write_rows(annotations, [{**ROW, "tokens": tokens, "issues": []}])
            out = folder / "trial"
            with patch("corpus.train.ROOT", folder):
                stats = train(s, annotations, {}, out, 1.0)
            self.assertEqual(stats["sentences"], 1)
            self.assertGreater(stats["nonzero_connections"], 0)
            self.assertGreater(stats["dimensions"][0], 1)
            self.assertIn("eval-size: 7", (out / "model").read_text(encoding="utf-8"))
            mix(out, folder / "mix", 0.01)
            self.assertEqual(analyze(folder / "mix", [["发", "。"]]), [["发", "。"]])


class ParallelTests(unittest.TestCase):
    def test_balanced_and_selective_controls(self):
        from corpus.parallel import conditions, views
        _, family = script_tools(SOURCE)
        t = Lexicon(SOURCE).decode("发。", SENTENCE)
        row = {**ROW, "family": family("发。"), "issues": [], "tokens": t}
        self.assertEqual(views(row, family)[0]["text"], "髮。")
        self.assertEqual(views(row, family)[0]["tokens"][0]["entry"], t[0]["entry"])
        self.assertEqual(row["tokens"][0]["w"], "发")
        other = {**row, "text": "手", "family": family("手"),
                 "tokens": [{"w": "手", "simplified": "手", "traditional": "手"}]}
        stats, variants = conditions([row, other], family)
        self.assertEqual(stats["traditional"], 1)
        self.assertEqual([len(o[0]) for o in variants.values()], [2, 3, 3, 4, 4])
        self.assertEqual(variants["paired"][1], 0.5)
        with self.assertRaises(ValueError):
            views({**row, "split": "diagnostic"}, family)

    def test_paired_differences(self):
        from corpus.parallel import paired_interval
        ref, other = [["打算"]], [["打", "算"]]
        self.assertEqual(paired_interval(ref, other, ref, samples=100), [1, 1])
        self.assertEqual(paired_interval(ref, ref, ref, samples=100), [0, 0])


class EvaluationTests(unittest.TestCase):
    def test_oov_uses_fixed_vocabulary_and_excludes_punctuation(self):
        from corpus.heldout import oov
        gold = [[("你", "PRON"), ("小強", "PROPN"), ("。", "PUNCT")]]
        result = oov(gold, [["你", "小", "強", "。"]], {"你"})
        self.assertEqual(result, {"count": 1, "matched": 0, "recall": 0.0})
        self.assertIsNone(oov(gold, [["你", "小強", "。"]], {"你", "小強"})["recall"])

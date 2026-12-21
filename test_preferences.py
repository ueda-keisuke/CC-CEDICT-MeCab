import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from corpus.correct import DATA, load
from corpus.preferences import (BORDER, FORMS, FORM_DEV, classes, context_side, cpp_neighbors,
                                cue_features, cue_rows, cue_texts, majorities, neighbor_cost, preferences)
from corpus.prepare import entries, script_tools
from corpus.revise import examples
from corpus.teacher import contrasts
from pos.annotation import HERE
from pos.source import Source


class ContextPreferencesTest(unittest.TestCase):
    def test_contexts_match_their_source_and_are_disjoint_from_diagnostics(self):
        source = Source.bundled()
        _, family = script_tools(entries())
        banned = {family(r["text"]) for r in contrasts()}
        for path in [*DATA.glob("*.txt"), HERE / "short.txt"]:
            banned.update(family("".join(words)) for words in load(path))
        view = {"zhgsd/train001": [("他", "PRON")]}
        for row in examples(DATA / "directionals.mecab", source, (view, view)):
            self.assertNotIn(family(row["text"]), banned, row["text"])
            banned.add(family(row["text"]))
        available = {(surface, pin) for t, s, pin, _ in source.rows.values() for surface in {t, s}}
        rows = list(cue_rows())
        self.assertTrue(rows)
        for text, at, w, label, neighbors in rows:
            self.assertIn((w, label[-1]), available)
            self.assertTrue(text.startswith(w, at))
            self.assertTrue(any(neighbors))
            self.assertNotIn(family(text), banned, text)
            banned.add(family(text))
        for path, probe in ((FORMS, False), (FORM_DEV, True)):
            for text, at, w, label, neighbors in cue_rows(path, spelling=True, probe=probe):
                self.assertIn(label, source.ids)
                self.assertEqual(label[1], text[at:at+1])
                self.assertEqual(w, label[1])
                self.assertEqual(any(neighbors), not probe)
                self.assertNotIn(family(text), banned, text)
                banned.add(family(text))
        self.assertTrue(all(family(text) in banned for text in cue_texts()))

    def test_traditional_alternatives_with_identical_pinyin(self):
        alternatives = {"面": {("麵", "面", "mian4"), ("面", "面", "mian4")}}
        rows = [("面", ("麵", "面", "mian4"), ("=碗", None)),
                ("面", ("面", "面", "mian4"), (None, "=墙"))]
        learned = preferences(rows, alternatives, marked=False)
        before, after = learned["面", ("麵", "面", "mian4")]
        self.assertLess(before["=碗"], 0)
        self.assertGreater(after["=墙"], 0)
        with self.assertRaises(ValueError):
            preferences([("面", ("麵", "面", "mian2"), ("=碗", None))], alternatives, marked=False)

    def test_reject_invalid_training_examples(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "examples"
            header = "sentence\tpinyin\ttag\tprevious\tnext\n"
            row = "兩[行]字。\thang2\tNOUN.CLF.NOM\t兩/NUM\t-\n"
            for wrong in (row * 2, row.replace("兩/NUM", "三/NUM"), row.replace("兩/NUM", "-"),
                          row.replace("兩/NUM", "兩/BAD"), row.replace("[", "")):
                with self.assertRaises(ValueError):
                    file.write_text(header + wrong, encoding="utf-8")
                    list(cue_rows(file))

    def test_lexical_context_is_specific_and_can_share_one_reciprocal_pair(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "cues.tsv"
            path.write_text("sentence\tpinyin\ttag\tprevious\tnext\n"
                            "她[在]聽歌。\tzai4\tADV.TIME\t她/PRON\t聽/LEX\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                list(cue_features(path, {}))
            row, = cue_features(path, {"聽": ("听", "聽")})
            self.assertEqual(row[-1], ("PRON", "=听"))
            state = context_side({"VERB": 5, "=听": -9}, None)
            self.assertEqual(neighbor_cost(state, context_side({}, "=听"), "VERB"), -9)
            self.assertEqual(neighbor_cost(state, context_side({}, "=看"), "VERB"), 5)
            self.assertEqual(neighbor_cost(state, None, "NOUN"), 0)
            self.assertIsNone(context_side({}, None))

    def test_model_supplies_neighbor_tags_but_never_the_training_reading(self):
        data = [("他 读过", 3, "guo5"), ("过河", 0, "guo4"), ("过了", 0, "guo4")]
        analyses = ["他\tPRON,*,*,*,ta1\n读\tVERB,*,*,*,du2\n过\tVERB,*,*,*,guo4\n",
                    "过河\tVERB,*,*,*,guo4 he2\n", "过\tAUX,*,*,*,guo5\n了\tPART,*,*,*,le5\n"]
        with patch("corpus.preferences.blocks", return_value=analyses):
            self.assertEqual(list(cpp_neighbors(None, data)), [
                ("过", "guo5", ("VERB", BORDER)), ("过", "guo4", (BORDER, "PART"))])

    def test_observe_two_readings_and_two_examples_of_the_context(self):
        rows = [("行", "hang2", ("NUM", "*")), ("行", "hang2", ("NUM", "NOUN"))]
        options = {"行": {"hang2", "xing2", "heng2"}}
        self.assertFalse(preferences(rows, options, marked=True))
        rows.append(("行", "xing2", ("ADV", "PART")))
        learned = preferences(rows, options, marked=True)
        self.assertNotIn(("行", "hang2"), learned)
        self.assertEqual(learned["行", "xing2"], [{"NUM": 7}, {}])
        self.assertEqual(learned["行", "heng2"], learned["行", "xing2"])

    def test_discriminate_tags_with_same_reading_both_directions(self):
        examples = [("會", "NOUN", ("CLF", None)), ("會", "AUX", ("PRON", "VERB"))]
        options = {"會": {"NOUN", "AUX"}}
        learned = preferences(examples, options, marked=False)
        self.assertLess(learned["會", "NOUN"][0]["CLF"], 0)
        self.assertGreater(learned["會", "AUX"][0]["CLF"], 0)
        self.assertLess(learned["會", "AUX"][1]["VERB"], 0)
        with self.assertRaises(ValueError):
            preferences(examples, {"會": {"AUX"}}, marked=False)

    def test_aligned_position_counts_once_with_high_agreement(self):
        a = {"zhgsd/train1": [("會", "AUX"), ("會", "AUX"), ("種", "NOUN")]}
        b = {"zhgsd/train1": [("会", "AUX"), ("会", "AUX"), ("种", "VERB")]}
        opts = {"会": {"AUX", "NOUN", "*"}, "种": {"VERB", "NOUN"}}
        groups = {"會": ("会", "會"), "種": ("种", "種")}
        with patch("corpus.preferences.ud", side_effect=[a, b]):
            self.assertEqual(majorities(["t", "s"], groups, opts), {("会", "NOUN"): 2})
        with patch("corpus.preferences.ud", side_effect=[a, b]):
            self.assertFalse(majorities(["t", "s"], {}, opts))
        with patch("corpus.preferences.ud", return_value={"zhgsd/dev1": []}):
            with self.assertRaises(ValueError):
                majorities(["t", "s"], groups, opts)

    def test_classifier_context_and_sentence_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "left-id.def"
            path.write_text("1 NOUN,CLF,UNIT,WORD\n0 BOS/EOS,*,*,*\n2 NOUN,COMMON,*,WORD\n")
            self.assertEqual(classes(path), {0: BORDER, 1: "CLF", 2: "NOUN"})
            path.write_text("1 ADJ,QUAL,*,WORD\n")
            with self.assertRaises(ValueError):
                classes(path)

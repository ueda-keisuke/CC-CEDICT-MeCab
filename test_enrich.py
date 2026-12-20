import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pos import enrich
from pos.annotation import as_entry, entry_id, parse_entry
from pos.cache import Cache
from pos.expand import pilot_keys, process, replay, sample_keys, summarize
from pos.source import Source, explicit

ROWS = [
    ("北京", "北京", "Bei3 jing1", "Beijing/"),
    ("大學", "大学", "da4 xue2", "university/"),
    ("北京大學", "北京大学", "Bei3 jing1 Da4 xue2", "Peking University/"),
    ("北大", "北大", "Bei3 Da4", "see 北京大學|北京大学[Bei3 jing1 Da4 xue2]/"),
    ("甲", "甲", "jia3", "see 乙[yi3]/"),
    ("乙", "乙", "yi3", "variant of 甲[jia3]/"),
    ("丙", "丙", "bing3", "see 乙[Yi3]/"),
    ("丁", "丁", "ding1", "see 北大[Bei3 Da4]/"),
    ("研究", "研究", "yan2 jiu1", "research/CL:項|项[xiang4]/to research/"),
    ("蜘", "蜘", "zhi1", "used in 蜘蛛[zhi1 zhu1]/"),
    ("某某", "某某", "mou3 mou3", "see also 甲[jia3]/"),
    ("畫蛇添足", "画蛇添足", "hua4 she2 tian1 zu2", "(idiom) to overdo it/"),
]


def example(tag="PROPN.NAME.ORG", **extra):
    detail = {"semantic": "NAME", "frames": [], "usage": [], "domain": "GENERAL",
              "zh": "一所大學", "example": "他在北京大学上学。", "collocation": "北京大學校友",
              "synonym": "", "antonym": "", "classifier": ""}
    return {"tag": tag, "form": "WORD", "detail": {**detail, **extra}}


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.s = Source(ROWS)
        self.ids = list(self.s.rows)

    def test_readings_and_parts_are_not_spelling_keys(self):
        row = ROWS[8]
        self.assertEqual(as_entry(row), parse_entry(
            "研究 研究 [yan2 jiu1] /research/CL:項|项[xiang4]/to research/"))
        self.assertNotEqual(entry_id(as_entry(row)), entry_id(as_entry((*row[:3], "research/"))))
        with self.assertRaises(ValueError):
            Source([row, row])

    def test_region_is_not_pronunciation_or_literal_meaning(self):
        f = explicit("(Tw) peanut (CL:顆|颗[ke1],粒[li4])", {})
        self.assertEqual([v["relation"] for v in f["links"]], ["classifier"] * 2)
        self.assertEqual(f["links"][0]["key"], ["顆", "颗", "ke1"])
        self.assertEqual(f["labels"][0]["kind"], "region")
        f = explicit("Taiwan pr. [pang2], [bang1], [bang4]", {})
        self.assertNotIn("labels", f)
        self.assertEqual(f["pronunciations"][0]["values"], ["pang2", "bang1", "bang4"])
        f = explicit("(lit.) x; (literary) y", {})
        self.assertEqual([x["kind"] for x in f["labels"]], ["usage", "register"])

    def test_redirects_stop_at_cycles_missing_targets_and_mentions(self):
        self.assertEqual(self.s.redirects(self.ids[4])["1"]["state"], "cycle")
        self.assertEqual(self.s.redirects(self.ids[6])["1"]["state"], "missing")
        self.assertEqual(self.s.redirects(self.ids[7])["1"]["path"], [self.ids[3], self.ids[2]])
        self.assertEqual(self.s.redirects(self.ids[10]), {})
        self.assertEqual(enrich.decode(self.s, self.ids[9])["pos"]["analyses"][0]["tag"], "X.MORPH")

    def test_empty_or_fabricated_candidates_are_rejected(self):
        k = self.ids[2]
        ans = {"1": [example()], "units": "北京 大學", "review": []}
        record = enrich.decode(self.s, k, ans)
        self.assertEqual(record["segmentation"]["cuts"], [2])
        two = enrich.decode(self.s, k, {**ans, "1": [example(), example(zh="一所高校")]})
        self.assertEqual(len(two["pos"]["analyses"]), 1)
        self.assertEqual(len(two["generated"]), 2)
        self.assertIn("same_pos_alternative", two["generated"][1]["issues"])
        alias = enrich.decode(self.s, self.ids[3])
        self.assertEqual(enrich.references(alias, {k: record})[0]["target"], k)
        self.assertEqual(alias["entry"]["pinyin"], "Bei3 Da4")
        self.assertFalse(alias["pos"]["analyses"])
        self.assertNotIn("units", enrich.request(self.s, self.ids[11], {})[0])
        for update in [{"units": "北 京 大 學"}, {"units": "北京 大学"}, {"1": []}, {"2": []},
                       {"1": [example(frames=["NP"])]}, {"1": [example("VERB.MAIN")]},
                       {"1": [example(usage=["TW", "TW"])]}, {"1": [example(usage=["SURPRISE"])]},
                       {"1": [example(domain="TW")]}, {"1": [example(zh="bad\nline")]},
                       {"1": [example(), example()]}, {"1": [{"tag": "NOUN.COMMON", "form": "WORD"}]}]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                enrich.decode(self.s, k, {**ans, **update})

    def test_cross_gloss_numbering_and_examples(self):
        k = self.ids[8]
        data, schema = enrich.request(self.s, k, {"gsd_upos": {"NOUN": 4, "VERB": 1}})
        self.assertEqual(set(data["parts"]), {"1", "3"})
        self.assertEqual(data["observed"], {"gsd_upos": {"NOUN": 4}})
        self.assertEqual(schema["required"], ["1", "3", "review"])
        answer = {"1": [example("NOUN.COMMON")], "3": [example("VERB.MAIN", frames=["NP"])],
                  "review": []}
        result = enrich.decode(self.s, k, answer)
        self.assertEqual(result["pos"]["notes"], [2])
        self.assertEqual(result["generated"][1]["part"], 3)
        self.assertIn("absent_headword_example", result["generated"][1]["issues"])
        del answer["3"]
        with self.assertRaises(ValueError):
            enrich.decode(self.s, k, answer)

    def test_updated_corpus_does_not_force_resending(self):
        k = self.ids[2]
        answer = {"1": [example()], "units": "北京 大學", "review": []}
        with tempfile.TemporaryDirectory() as tmp, patch("pos.cache.ask") as rpc:
            args = argparse.Namespace(cache=Path(tmp) / "lex.sqlite", limit=1, socket="mock",
                                      model="debug", retry_failed=False)
            rpc.return_value = json.dumps(answer), "stop", {"prompt_tokens": 1, "completion_tokens": 1}
            keys = [self.ids[3], k]
            old = {k: {"gsd_upos": {"PROPN": 2}}}
            with Cache(args, "lexical", enrich.prompt(), 4096) as cache:
                good = process(self.s, keys, old, cache)
                self.assertEqual(good[1], [])
                self.assertEqual(len(good[2]), 1)
            with Cache(args, "lexical", enrich.prompt(), 4096) as cache:
                self.assertEqual(process(self.s, keys, {}, cache), good)
                self.assertEqual(cache.stats["new_evidence"], 1)
            saved = Path(tmp) / "answers.jsonl"
            saved.write_text(json.dumps(good[2][0]) + "\n", encoding="utf-8")
            self.assertEqual(replay(saved, self.s, keys), good[0])
            self.assertEqual(list(replay(saved, self.s, iter(keys))), keys)
            with self.assertRaises(ValueError):
                replay(saved, self.s, keys + [self.ids[8]])
            rpc.assert_called_once()

    def test_offline_import_persists_and_only_new_entries_use_the_limit(self):
        k = self.ids[2]
        answer = {"1": [example()], "units": "北京 大學", "review": []}
        with tempfile.TemporaryDirectory() as tmp, patch("pos.cache.ask") as rpc:
            path = Path(tmp) / "saved.jsonl"
            args = argparse.Namespace(cache=Path(tmp) / "lex.sqlite", limit=0, socket=None,
                                      model="debug", retry_failed=False)
            path.write_text(json.dumps({"id": k, "answer": answer}) + "\n", encoding="utf-8")
            keys = [self.ids[0], k, self.ids[3]]
            with Cache(args, "lexical", enrich.prompt(), 4096, initialize=True) as cache:
                got, pending, answers = process(self.s, keys, {}, cache, imports=[path, path])
                self.assertEqual(list(got), keys[1:])
                self.assertEqual(pending, [{"id": keys[0], "error": "pending"}])
                self.assertEqual(answers, [{"id": k, "answer": answer}])
                self.assertEqual(cache.stats["imported"], 1)
                self.assertIsNone(cache.original(k))
            rpc.assert_not_called()
            args.socket, args.limit = "mock", 1
            rpc.return_value = json.dumps({"1": [example()], "review": []}), "stop", {
                "prompt_tokens": 10, "completion_tokens": 5}
            with Cache(args, "lexical", enrich.prompt(), 4096) as cache:
                got, pending, answers = process(self.s, keys, {}, cache)
                self.assertFalse(pending)
                self.assertEqual(list(got), keys)
                self.assertEqual(cache.stats["from_export"], 1)
                self.assertEqual(cache.stats["calls"], 1)
                self.assertEqual(len(answers), 2)
                answer["review"] = ["USAGE"]
                path.write_text(json.dumps({"id": k, "answer": answer}) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Conflicting imported"):
                    process(self.s, keys, {}, cache, imports=[path])
            rpc.assert_called_once()

    def test_import_rejects_broken_exports_before_any_new_request(self):
        with tempfile.TemporaryDirectory() as tmp, patch("pos.cache.ask") as rpc:
            path = Path(tmp) / "saved.jsonl"
            args = argparse.Namespace(cache=Path(tmp) / "lex.sqlite", limit=3, socket="mock",
                                      model="debug", retry_failed=False)
            good = {"id": self.ids[0], "answer": {"1": [example()], "review": []}}
            with Cache(args, "lexical", enrich.prompt(), 4096) as cache:
                for bad in (good, {"id": self.ids[1], "answer": {}}, {"id": [], "answer": {}}):
                    path.write_text(json.dumps(good) + "\n" + json.dumps(bad), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        process(self.s, self.ids, {}, cache, imports=[path])
                    self.assertEqual(cache.db.execute("SELECT COUNT(*) FROM imported").fetchone()[0], 0)
            rpc.assert_not_called()


class SlotTests(unittest.TestCase):
    def test_one_slot_per_use_and_replay(self):
        from pos import layered
        s = Source(ROWS)
        key = list(s.rows)[2]
        data, schema = layered.request(s, key, {})
        self.assertEqual(data["preferred"], "北京 大學")
        self.assertEqual(schema["required"], ["units", "senses"])
        self.assertNotIn("{{", layered.prompt())
        record = example(example="他在~读书。", collocation="~校友", usage=["TW", "TW"])
        answer = {"units": "北京 大學", "senses": {"1": [record], "review": ["USAGE", "USAGE"]}}
        result = layered.decode(s, key, answer)
        self.assertEqual(answer["senses"]["1"][0]["detail"]["example"], "他在~读书。")
        self.assertEqual(result["generated"][0]["detail"]["example"], "他在北京大学读书。")
        self.assertEqual(result["generated"][0]["detail"]["usage"], ["TW"])
        self.assertEqual({x["issue"] for x in result["alignment_issues"]},
                         {"duplicate_review", "duplicate_usage"})
        self.assertEqual(result["pos"]["review"], ["USAGE"])
        self.assertEqual(result["segmentation"]["rule_cuts"], [2])
        for bad in ("他在大学读书。", "去~~", 4):
            record["detail"]["example"] = bad
            with self.assertRaises(ValueError):
                layered.decode(s, key, answer)

    def test_observations_only_flag_a_discrepancy(self):
        from pos.reconcile import checks
        s = Source(ROWS)
        key = list(s.rows)[8]
        answer = {"1": [example("NOUN.COMMON")], "3": [example("VERB.MAIN", frames=["NP"])],
                  "review": []}
        record = enrich.decode(s, key, answer)
        data = {"gsd_upos": {"ADV": 3, "VERB": 20}, "gsd_complements": {"obj": 10, "xcomp": 2},
                "gsd_classifiers": {"項": 2}, "teacher": {"NOUN.COMMON:WORD": 3}}
        signals = {s["kind"]: s for s in checks(record, data)}
        self.assertEqual(signals["gsd_pos"]["value"], "ADV")
        self.assertEqual(signals["gsd_complement"]["value"], "VP")
        self.assertNotIn("gsd_classifier", signals)
        self.assertNotIn("teacher_pos", signals)
        self.assertEqual(record["generated"][1]["detail"]["frames"], ["NP"])


class BindingTests(unittest.TestCase):
    def test_saved_pilot_covers_each_requested_gloss_in_order(self):
        from pos.annotation import HERE
        from pos.frame_score import score
        source = Source.bundled()
        keys = pilot_keys(source)
        sample = sample_keys(source)
        self.assertEqual((len(keys), len(sample)), (132, 256))
        self.assertFalse(set(keys) & set(sample))
        path = HERE / "results" / "expanded.jsonl"
        records = replay(path, source, keys)
        self.assertEqual(list(records), keys)
        report = summarize(records, pilot=True)
        published = json.loads((path.parent / "expansion.json").read_text(
            encoding="utf-8"))["pos_first_slots"]
        for name, data in report.items():
            self.assertEqual(data, published[name])
        self.assertEqual(score(records), published["verb_frames"])
        more = replay(path.parent / "sample.jsonl", source, sample)
        sample_report = json.loads((path.parent / "expansion.json").read_text(
            encoding="utf-8"))["sample"]
        self.assertEqual(list(more), sample)
        for name, data in summarize(more).items():
            self.assertEqual(data, sample_report[name])

    def test_reverse_binding_preserves_multiple_uses_and_part_numbers(self):
        from copy import deepcopy
        from pos import bound
        s = Source(ROWS)
        k = list(s.rows)[8]
        data, grammar = bound.request(s, k, {"gsd_complements": {"obj": 2}})
        self.assertEqual(list(data["parts"]), ["1", "3"])
        self.assertTrue(grammar.startswith("root ::="))
        self.assertIn("next3 ::=", grammar)
        self.assertNotIn("next2 ::=", grammar)
        self.assertNotIn("{{", bound.prompt())
        noun = {"tag": "NOUN.COMMON", "form": "WORD"}
        verb = {"tag": "VERB.MAIN", "form": "WORD"}
        def profile(n, item):
            detail = example(example="他喜欢~。", collocation="~成果",
                             frames=[] if item == noun else ["NP"])["detail"]
            return {"part": n, **item, "detail": detail}
        answer = {"1": [noun, verb], "3": [verb], "review": [],
                  "profiles": [profile(3, verb), profile(1, verb), profile(1, noun)]}
        record = bound.decode(s, k, answer)
        self.assertEqual(record["pos"]["notes"], [2])
        self.assertEqual([t["part"] for t in record["generated"]], [1, 1, 3])
        self.assertEqual(record["pos"]["analyses"][1]["parts"], [1, 3])
        slots = deepcopy(answer)
        detail = slots["profiles"][-1]["detail"]
        detail.update(example="他喜欢～。", collocation="~成果")
        decoded = bound.decode(s, k, slots)["generated"][0]["detail"]
        self.assertEqual(decoded["example"], "他喜欢研究。")
        self.assertEqual(decoded["collocation"], "研究成果")
        self.assertEqual(detail["example"], "他喜欢～。")
        detail["example"] = "他喜欢。"
        with self.assertRaises(ValueError):
            bound.decode(s, k, slots)
        for invalid in ([], answer["profiles"][1:], answer["profiles"][::-1],
                        answer["profiles"] * 2):
            with self.assertRaises(ValueError):
                bound.decode(s, k, {**answer, "profiles": invalid})
        wrong = deepcopy(answer)
        wrong["profiles"][0]["part"] = 1
        with self.assertRaises(ValueError):
            bound.decode(s, k, wrong)

    def test_partial_projection_keeps_only_existing_ids_and_rule_rows(self):
        s = Source(ROWS)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.jsonl"
            path.touch()
            records = replay(path, s)
            self.assertIn(list(s.rows)[3], records)
            self.assertNotIn(list(s.rows)[0], records)
            with self.assertRaises(ValueError):
                replay(path, s, list(s.rows))

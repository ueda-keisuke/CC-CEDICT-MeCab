import argparse
import json
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from pos import full, paired
from pos.receipts import audit, check_input
from pos.cache import Cache, digest, pack
from pos.expand import raw_answers, replay, scoped_answers, with_reference
from pos.lookup import display, lookup
from pos.reconcile import checks
from pos.source import Source

ROWS = [
    ("研究", "研究", "yan2 jiu1", "research/CL:項|项[xiang4]/to research/"),
    ("行", "行", "hang2", "row/"),
    ("行", "行", "xing2", "to walk/"),
    ("丁", "丁", "Ding1", "surname Ding/"),
    ("蘋果", "苹果", "ping2 guo3", "apple/"),
    ("梹", "梹", "bin1", "variant of 檳|槟[bin1]/"),
    ("北京", "北京", "Bei3 jing1", "Beijing/"),
    ("大學", "大学", "da4 xue2", "university/"),
    ("北京大學", "北京大学", "Bei3 jing1 Da4 xue2", "Peking University/"),
]


def detail(n=1, tag="NOUN.COMMON"):
    return [n, tag, "ACTION" if tag == "VERB.MAIN" else "OBJECT",
            ["NP"] if tag == "VERB.MAIN" else [], [], "GENERAL", "释义", "我喜欢~。", "~店", "", "", ""]


def one(tag="NOUN.COMMON"):
    return {"1": [tag], "review": [], "details": [detail(1, tag)]}


def previous():
    profile = {"part": 1, "tag": "NOUN.COMMON", "form": "WORD",
               "detail": dict(zip(paired.FIELDS, detail()[2:], strict=True))}
    return {"1": [{"tag": "NOUN.COMMON", "form": "WORD"}], "review": [], "profiles": [profile]}


class PairedTest(unittest.TestCase):
    def setUp(self):
        self.source = Source(ROWS)
        self.keys = list(self.source.rows)

    def test_mixed_archives_apply_edits_to_imported_pilots_in_either_order(self):
        from pos.annotation import HERE
        source = Source.bundled()
        key = source.ids["過來", "过来", "guo4 lai2"]
        original = dict(raw_answers(HERE / "results/expanded.jsonl"))[key]
        edited = full.from_export(source, key, original)
        self.assertEqual(edited["model_pos"]["analyses"][0]["form"], "SEP")
        self.assertEqual(edited["pos"]["analyses"], [
            {"tag": "VERB.MAIN", "form": "WORD", "parts": [1]},
            {"tag": "VERB.RESULT", "form": "WORD", "parts": [2, 3, 4]}])
        second = source.ids["日語", "日语", "Ri4 yu3"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mixed.jsonl"
            rows = [pack({"id": key, "answer": original}), pack({"id": second, "answer": one()})]
            for order in (rows, rows[::-1]):
                path.write_text("\n".join(order) + "\n", encoding="utf-8")
                self.assertEqual(replay(path, source, [key, second])[key], edited)
                record, = lookup(source, path, ["過來", "过来"], pinyin="guo4 lai2")
                self.assertEqual(record["pos"], edited["pos"])
                self.assertEqual(record["pending_uses"], edited["generated"])

    def test_one_source_pair_and_all_numbered_parts(self):
        data, grammar = paired.request(self.source, self.keys[0], {"gsd_upos": {"NOUN": 4}})
        self.assertEqual(data, {"traditional": "研究", "simplified": "研究", "pinyin": "yan2 jiu1",
                                "parts": {"1": "research", "3": "to research"},
                                "check": {"2": "CL:項|项[xiang4]"}, "observed": {"gsd_upos": {"NOUN": 4}}})
        self.assertIn("last3", grammar)
        self.assertEqual(check_input(ROWS[0], data, full.TASK)["editorial_parts_sent"], 1)
        pilot = {k: v for k, v in data.items() if k != "check"}
        self.assertEqual(check_input(ROWS[0], pilot, "lexical")["editorial_parts_preclassified"], 1)
        with self.assertRaises(ValueError):
            check_input(ROWS[0], pilot, full.TASK)
        raw = {"1": ["NOUN.COMMON"], "3": ["VERB.MAIN"], "check": {"2": ["META", ""]},
               "details": [detail(3, "VERB.MAIN"), detail()], "review": []}
        record = paired.decode(self.source, self.keys[0], raw)
        self.assertEqual([r["part"] for r in record["generated"]], [1, 3])
        self.assertEqual(record["pos"]["notes"], [2])
        self.assertEqual(record["generated"][1]["detail"]["frames"], ["NP"])
        for update in ({"check": {}}, {"details": list(reversed(raw["details"]))},
                       {"details": [detail()]}, {"1": []}, {"4": ["VERB.MAIN"]},
                       {"review": ["SURNAME"]}, {"details": [detail(3, "VERB.MAIN"), detail()[:-1]]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                paired.decode(self.source, self.keys[0], {**raw, **update})

    def test_short_units_and_headword_slot_use_the_correct_spelling(self):
        k = self.keys[-1]
        data, _ = paired.request(self.source, k, {})
        self.assertEqual(data["preferred"], "北京 大學")
        raw = {**one("PROPN.NAME.ORG"), "units": "北京 大學"}
        r = paired.decode(self.source, k, raw)
        self.assertEqual(r["segmentation"]["cuts"], [2])
        self.assertEqual(r["generated"][0]["detail"]["example"], "我喜欢北京大学。")
        with self.assertRaisesRegex(ValueError, "short-unit"):
            paired.decode(self.source, k, {**raw, "units": "北 京 大 学"})

    def test_metadata_is_reviewed_without_inventing_a_reading(self):
        k = self.keys[5]
        data, schema = paired.request(self.source, k, {})
        self.assertFalse(data["parts"])
        self.assertTrue(data["check"])
        self.assertIn("proposal", schema)
        alias = {"check": {"1": ["VARIANT", "NOUN.COMMON"]}, "review": [], "details": []}
        r = paired.decode(self.source, k, alias)
        self.assertEqual(r["pos"]["analyses"], [])
        self.assertEqual(r["pos"]["unresolved"], [1])
        self.assertTrue(r["editorial"]["1"]["consistent"])
        disagree = paired.decode(self.source, self.keys[3], alias)
        self.assertIn("editorial_conflict", [e["kind"] for e in checks(disagree, {})])
        self.assertEqual(disagree["pos"]["analyses"][0]["tag"], "PROPN.NAME.SURNAME")
        for value in (["SEE", "X"], ["VARIANT", "BAD"], ["META"], ["BOUND", ""]):
            with self.assertRaises(ValueError):
                paired.decode(self.source, k, {**alias, "check": {"1": value}})

    def test_original_and_multi_class_entries_share_the_normalized_contract(self):
        k = self.keys[4]
        self.assertEqual(paired.decode(self.source, k, one()), full.bound.decode(self.source, k, previous()))
        raw = {"1": ["VERB.MAIN", "NOUN.COMMON"], "review": ["USAGE"],
               "details": [detail(), detail(1, "VERB.MAIN")]}
        self.assertEqual(len(paired.decode(self.source, k, raw)["pos"]["analyses"]), 2)
        raw = {"1": ["DEFER"], "review": ["UNCERTAIN"], "details": [[1, "DEFER"]]}
        self.assertEqual(paired.decode(self.source, k, raw)["pos"]["unresolved"], [1])

    def test_only_matching_single_target_references_can_supply_a_tag(self):
        from corpus.train import candidates
        rows = [
            ("五", "五", "wu3", "five/"),
            ("㐅", "㐅", "wu3", "old variant of 五[wu3]/"),
            ("甲", "甲", "jia3", "variant of 五[wu3]/"),
            ("台安", "台安", "Tai2 an1", "see 檯安縣|台安县[Tai2 an1 Xian4]/"),
            ("檯安縣", "台安县", "Tai2 an1 Xian4", "Tai'an County/"),
            ("檯安", "台安", "Tai2 an1", "see 檯安縣|台安县[Tai2 an1 Xian4]/"),
        ]
        src = Source(rows)
        five, variant, mismatch, different, county, short = src.rows

        def suggestion(k, kind, tag):
            return paired.decode(src, k, {"check": {"1": [kind, tag]}, "review": [], "details": []})

        place = "PROPN.NAME.PLACE"
        # The full name can be analyzed independently of its segmentation.
        town = one(place)
        if "units" in paired.payload(src, county, {}):
            town["units"] = "檯安縣"
        records = {five: paired.decode(src, five, one("NUM.CARD")),
                   variant: suggestion(variant, "VARIANT", "NUM.CARD"),
                   mismatch: suggestion(mismatch, "VARIANT", "NUM.CARD"),
                   county: paired.decode(src, county, town),
                   different: suggestion(different, "SHORT", place),
                   short: suggestion(short, "SHORT", place)}
        tags, _ = candidates([], records)
        self.assertEqual(tags[five], tags[variant])
        self.assertEqual(tags[county], tags[short])
        self.assertNotIn(mismatch, tags)
        self.assertNotIn(different, tags)
        self.assertEqual(records[short]["pos"]["unresolved"], [1])
        records[short] = suggestion(short, "SHORT", "NOUN.COMMON")
        self.assertIsNone(paired.supported_reference(records[short], records))
        records[five]["pos"]["review"].append("UNCERTAIN")
        self.assertIsNone(paired.supported_reference(records[variant], records))

    def test_all_place_references_must_support_the_same_class_and_reading(self):
        from corpus.train import candidates
        src = Source([("西安", "西安", "Xi1 an1", "see 西安市[Xi1 an1 Shi4]/see 西安區|西安区[Xi1 an1 Qu1]/"),
                      ("西安市", "西安市", "Xi1 an1 Shi4", "Xi'an city/"),
                      ("西安區", "西安区", "Xi1 an1 Qu1", "Xi'an district/")])
        head, city, district = src.rows
        place = "PROPN.NAME.PLACE"
        raw = {"check": {"1": ["SHORT", place], "2": ["SEE", ""]}, "review": [], "details": []}
        ref = paired.decode(src, head, raw)
        records = {head: ref, city: paired.decode(src, city, one(place)),
                   district: paired.decode(src, district, one(place))}
        self.assertIsNone(paired.supported_reference(ref, {city: records[city]}))
        combined = with_reference(ref, records)
        self.assertEqual(combined["reference_pos"]["targets"], [city, district])
        self.assertEqual(combined["pos"]["unresolved"], [1, 2])
        tags, _ = candidates([], records)
        self.assertEqual(tags[head], tags[city])
        output = StringIO()
        with redirect_stdout(output):
            display({**combined, "checks": []})
        self.assertEqual(output.getvalue().count(place), 2)
        for field, value in [("pinyin", "Xi1 an4 Qu1"), ("traditional", "西岸區"), ("simplified", "西岸区")]:
            with patch.dict(records[district]["entry"], {field: value}):
                self.assertIsNone(paired.supported_reference(ref, records))
        with patch.dict(ref["editorial"]["1"], {"kind": "SEE", "proposal": ""}):
            self.assertEqual(paired.supported_reference(ref, records)["basis"], "place_gloss")
            with patch.dict(records[city]["entry"]["parts"], {"2": "a personal name"}):
                self.assertIsNone(paired.supported_reference(ref, records))
        with patch.dict(ref["editorial"]["1"], {"proposal": "NOUN.COMMON"}):
            self.assertIsNone(paired.supported_reference(ref, records))
        ref["editorial"]["2"].update(kind="SHORT", proposal=place)
        self.assertEqual(paired.supported_reference(ref, records)["parts"], [1, 2])
        records[district]["pos"]["analyses"][0]["tag"] = "NOUN.COMMON"
        self.assertIsNone(paired.supported_reference(ref, records))

    def test_place_without_a_proposal_requires_a_named_source_and_exact_suffix(self):
        src = Source([("海南", "海南", "Hai3 nan2", "see 海南島|海南岛[Hai3 nan2 Dao3]/"),
                      ("海南島", "海南岛", "Hai3 nan2 Dao3", "Hainan Island, south of Guangdong/")])
        head, island = src.rows
        ref = paired.decode(src, head, {"check": {"1": ["SEE", ""]}, "review": [], "details": []})
        target = paired.decode(src, island, one("PROPN.NAME.PLACE"))
        result = paired.supported_reference(ref, {island: target})
        self.assertEqual((result["part"], result["basis"]), (1, "place_gloss"))
        for gloss in ["Hainandao Island", "an island", "Hainan Province", "Hainan islander"]:
            with patch.dict(target["entry"]["parts"], {"1": gloss}):
                self.assertIsNone(paired.supported_reference(ref, {island: target}))
        with patch.dict(target["entry"], {"pinyin": "Hai3 nan2 Dao4"}):
            self.assertIsNone(paired.supported_reference(ref, {island: target}))
        with patch.dict(ref["entry"], {"pinyin": "hai3 nan2"}):
            self.assertFalse(paired.named_in_gloss(ref["entry"], target["entry"]))

    def test_shared_variant_can_use_a_unique_tag_but_cannot_override_a_disagreement(self):
        src = Source([("發布", "发布", "fa1 bu4", "to announce/"),
                      ("發佈", "发布", "fa1 bu4", "variant of 發布|发布[fa1 bu4]/"),
                      ("発布", "発布", "fa1 bu4", "variant of 發布|发布[fa1 bu4]/"),
                      ("发佈", "发布", "fa1 bu4", "old variant of 發布|发布[fa1 bu4]/")])
        head, shared, different, old = src.rows
        raw = {"check": {"1": ["VARIANT", ""]}, "review": [], "details": []}
        records = {k: paired.decode(src, k, one("VERB.MAIN") if k == head else raw) for k in src.rows}
        result = paired.supported_reference(records[shared], records)
        self.assertEqual((result["tag"], result["basis"]), ("VERB.MAIN", "shared_variant"))
        for key in (different, old):
            self.assertIsNone(paired.supported_reference(records[key], records))
        records[shared]["editorial"]["1"]["proposal"] = "NOUN.COMMON"
        self.assertIsNone(paired.supported_reference(records[shared], records))
        records[shared]["editorial"]["1"]["proposal"] = ""
        records[head]["pos"]["analyses"].append({"tag": "NOUN.COMMON", "form": "WORD", "parts": [1]})
        self.assertIsNone(paired.supported_reference(records[shared], records))

    def test_autonomous_area_requires_a_matching_shortening_in_both_scripts_and_reading(self):
        def place(t, s, pin, gloss="Sanjiang Dong Autonomous County"):
            return {"traditional": t, "simplified": s, "pinyin": pin, "parts": {"1": gloss}}

        full = place("三江侗族自治縣", "三江侗族自治县", "San1 jiang1 Dong4 zu2 Zi4 zhi4 xian4")
        short = place("三江", "三江", "San1 jiang1")
        self.assertTrue(paired.short_place(short, full))
        self.assertTrue(paired.short_place(place("三江縣", "三江县", "San1 jiang1 Xian4"), full))
        for bad in (place("三江", "三江", "San1 jiang4"), place("三江", "二江", "San1 jiang1"),
                    place("三江區", "三江区", "San1 jiang1 Qu1"), place("三", "三", "San1")):
            self.assertFalse(paired.short_place(bad, full))
        self.assertFalse(paired.short_place(short, {**full, "parts": {"1": "a river"}}))

    def test_verified_character_substitution_in_a_variant_and_an_idiom(self):
        src = Source([
            ("佳賓", "佳宾", "jia1 bin1", "variant of 嘉賓|嘉宾[jia1 bin1]/"),
            ("嘉賓", "嘉宾", "jia1 bin1", "honored guest/"),
            ("一掃而光", "一扫而光", "yi1 sao3 er2 guang1", "see 一掃而空|一扫而空[yi1 sao3 er2 kong1]/"),
            ("一掃而空", "一扫而空", "yi1 sao3 er2 kong1", "(idiom) to clean out/"),
            ("嘉", "嘉", "jia1", "excellent/"), ("佳", "佳", "jia1", "fine/"),
            ("空", "空", "kong1", "empty/"), ("光", "光", "guang1", "used up/")])
        first, base, alias, idiom, *_ = src.rows

        def ref(key, kind):
            return paired.decode(src, key, {"check": {"1": [kind, ""]}, "review": [], "details": []})

        detail_row = detail(1, "VERB.MAIN")
        detail_row[1] += "/IDIOM"
        records = {first: ref(first, "VARIANT"), base: paired.decode(src, base, one("NOUN.COMMON.HUMAN")),
                   alias: ref(alias, "SEE"), idiom: paired.decode(src, idiom,
                   {"1": ["VERB.MAIN/IDIOM"], "review": [], "details": [detail_row]})}
        self.assertEqual(records[first]["substitution_index"], 0)
        self.assertEqual(paired.supported_reference(records[first], records)["basis"], "aligned_variant")
        records[alias]["segmentation"] = {"cuts": [2], "blocked": False}
        row = with_reference(records[alias], records)
        self.assertEqual(row["reference_pos"]["basis"], "idiom_reference")
        self.assertTrue(row["segmentation"]["blocked"])
        self.assertFalse(records[alias]["segmentation"]["blocked"])
        self.assertEqual(row["entry"]["pinyin"], "yi1 sao3 er2 guang1")
        self.assertEqual(row["pos"]["unresolved"], [1])
        records[idiom]["entry"]["parts"]["1"] = "to clean out"
        self.assertIsNone(paired.supported_reference(records[alias], records))
        absent = src.vocabulary - {("佳", "佳", "jia1")}
        self.assertIsNone(paired.single_change(src.rows[first][:3], src.rows[base][:3], absent))
        self.assertIsNone(paired.single_change(("佳賓", "佳宾", "jia1 bin4"), src.rows[base][:3],
                                              src.vocabulary))

    def test_erhua_requires_exact_suffix_and_never_changes_reading(self):
        src = Source([("小孩", "小孩", "xiao3 hai2", "child/"),
                      ("小孩兒", "小孩儿", "xiao3 hai2 r5", "erhua variant of 小孩[xiao3 hai2]/")])
        head, alias = src.rows
        raw = {"check": {"1": ["VARIANT", ""]}, "review": [], "details": []}
        if "units" in paired.payload(src, alias, {}):
            raw["units"] = "小孩兒"
        records = {head: paired.decode(src, head, one("NOUN.COMMON.HUMAN")),
                   alias: paired.decode(src, alias, raw)}
        row = with_reference(records[alias], records)
        self.assertEqual(row["reference_pos"]["basis"], "erhua_variant")
        self.assertEqual(row["entry"]["pinyin"], "xiao3 hai2 r5")
        for field, wrong in (("simplified", "小孩"), ("traditional", "小孩儿"), ("pinyin", "xiao3 hai2 er2")):
            changed = {**row, "entry": {**row["entry"], field: wrong}}
            self.assertIsNone(paired.supported_reference(changed, records))

    def test_wrong_spelling_or_missing_gloss_cannot_be_used_as_cached_input(self):
        k = self.keys[4]
        original = full.source_payload(self.source, k, {})
        for altered in ({"traditional": "苹果"}, {"simplified": "蘋果"}, {"pinyin": "wrong"}, {"parts": {}}):
            with self.assertRaises(ValueError):
                full.source_payload(self.source, k, {}, {**original, **altered})

    def test_sparse_named_relations_keep_their_own_roles(self):
        k = self.keys[4]
        old = one()
        old["details"][0][-2] = "个"
        use = paired.decode(self.source, k, old)["generated"][0]
        self.assertEqual(use["pending_relations"], {"antonym": "个"})
        self.assertIn("positional_relations", use["issues"])
        self.assertEqual(use["detail"]["antonym"], "")
        raw = one()
        raw["details"][0][-3:] = [{"量词": "个"}]
        actual = paired.decode(self.source, k, raw)["generated"][0]["detail"]
        self.assertEqual((actual["synonym"], actual["antonym"], actual["classifier"]), ("", "", "个"))
        raw["details"][0][-1] = {"近义词": "林檎", "量词": "个"}
        actual = paired.decode(self.source, k, raw)["generated"][0]["detail"]
        self.assertEqual((actual["synonym"], actual["antonym"], actual["classifier"]), ("林檎", "", "个"))
        raw["details"][0][8:] = ["~recipe", {"反义词": "个"}]
        issues = checks(paired.decode(self.source, k, raw), {})
        self.assertEqual({i["kind"] for i in issues}, {"possible_classifier_in_antonym", "latin_collocation"})
        for invalid in ({"other": "个"}, {"量词": ""}, {"量词": 1}, ["个"]):
            raw["details"][0][-1] = invalid
            with self.assertRaisesRegex(ValueError, "named relations"):
                paired.decode(self.source, k, raw)
        verb = one("VERB.MAIN")
        verb["details"][0][-3:] = [{"量词": "个"}]
        with self.assertRaisesRegex(ValueError, "named relations"):
            paired.decode(self.source, self.keys[2], verb)

    def test_only_exact_repeated_profiles_collapse_and_leave_the_raw_stack_intact(self):
        key = self.keys[4]
        raw = {"1": ["NOUN.COMMON"] * 3, "review": [], "details": [detail(), detail(), detail()]}
        raw["details"][0][6] = "水果"
        original = pack(raw)
        record = paired.decode(self.source, key, raw)
        self.assertEqual(pack(raw), original)
        self.assertEqual([v["detail"]["zh"] for v in record["generated"]], ["释义", "水果"])
        self.assertEqual(record["alignment_issues"], [{"part": 1, "index": 1, "issue": "duplicate_profile"}])
        self.assertIn("same_pos_alternative", record["generated"][1]["issues"])
        self.assertIn("duplicate_profile", {item["kind"] for item in checks(record, {})})
        raw["details"][1][0] = 2
        with self.assertRaisesRegex(ValueError, "Mismatched detail"):
            paired.decode(self.source, key, raw)
        raw["details"].pop(1)
        with self.assertRaisesRegex(ValueError, "Missing candidate"):
            paired.decode(self.source, key, raw)

    def test_fullwidth_space_in_text_does_not_rewrite_raw_output_or_allow_controls(self):
        k = self.keys[4]
        raw = one()
        raw["details"][0][7] = "我喜欢　~。"
        r = paired.decode(self.source, k, raw)
        self.assertEqual(r["generated"][0]["detail"]["example"], "我喜欢 苹果。")
        self.assertEqual(raw["details"][0][7], "我喜欢　~。")
        self.assertEqual(r["alignment_issues"][0]["issue"], "unicode_space")
        raw["details"][0][7] = "我喜欢\n~。"
        with self.assertRaisesRegex(ValueError, "Invalid detail"):
            paired.decode(self.source, k, raw)

    def test_existing_hash_selects_only_the_exact_recorded_text_grammar(self):
        data, grammar = paired.request(self.source, self.keys[0], {})
        old = paired.grammar(data, legacy_text=True)
        self.assertNotEqual(old, grammar)
        self.assertIn("sentence{0,19} slot sentence", grammar)
        self.assertNotIn("sentence{", old)
        self.assertEqual(full.request_grammar(data), (grammar, "bounded"))
        limited = paired.grammar(data, limit=1)
        self.assertIn("next1depth4 ::= last1\n", grammar)
        self.assertNotIn("depth5", grammar)
        self.assertIn("next1 ::= last1\n", limited)
        self.assertNotIn("depth2", limited)
        for rule, name in ((grammar, "bounded"), (old, "previous"), (limited, "single"),
                           (paired.grammar(data, limit=None), "restricted")):
            signature = digest([data, rule])
            self.assertEqual(full.request_grammar(data, signature), (rule, name))
            with self.assertRaisesRegex(ValueError, "changed"):
                full.request_grammar({**data, "simplified": "研究生"}, signature)


class FullRunTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.source = Source(ROWS[1:5])
        self.ids = list(self.source.rows)
        evidence = self.base / "evidence.jsonl"
        evidence.touch()
        self.args = argparse.Namespace(cache=self.base / "full.sqlite", evidence=evidence, jobs=2,
                                       model="test", limit=2, retry_failed=False, socket="mock",
                                       order="id", every=1, reuse_answers=[])
        self.out = StringIO()
        quiet = redirect_stdout(self.out)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def cache(self):
        return Cache(self.args, full.TASK, paired.prompt(), full.MAX_TOKENS)

    def test_loop_resume_and_complete_export(self):
        pilot = self.base / "pilot.jsonl"
        pilot.write_text(pack({"id": self.ids[0], "answer": previous()}) + "\n", encoding="utf-8")
        self.args.reuse_answers = [pilot]
        requested = []
        barrier = threading.Barrier(2, timeout=10)

        def ask(path, system, data, grammar, max_tokens):
            requested.append((data["traditional"], data["simplified"], data["pinyin"]))
            if len(requested) <= 2:
                barrier.wait()
            if data["traditional"] == "丁":
                raw = {"check": {"1": ["SURNAME", "PROPN.NAME.SURNAME"]}, "review": [], "details": []}
            else:
                raw = one("VERB.MAIN" if data["pinyin"] == "xing2" else "NOUN.COMMON")
            return pack(raw), "stop", {"prompt_tokens": 100, "completion_tokens": 50}

        with patch("pos.cache.ask", side_effect=ask):
            with self.cache() as c:
                stats = full.run(c, self.source, {}, self.args)
                self.assertEqual(stats["valid"], 2)
                self.assertEqual(full.report(c, self.source)["coverage"]["pending"], 1)
                with self.assertRaisesRegex(ValueError, "Missing 1 Qwen"):
                    full.save(c, self.source, {}, self.base / "incomplete")
            self.args.reuse_answers.clear()
            with self.cache() as c:
                self.assertEqual(full.run(c, self.source, {}, self.args)["calls"], 1)
                self.assertFalse(full.run(c, self.source, {}, self.args))
                result = full.save(c, self.source, {}, self.base / "ready")
                full.save(c, self.source, {}, self.base / "again")
                self.assertEqual(result["coverage"]["entries"], 4)
                self.assertEqual(result["usage"]["previous"], 1)
                self.assertEqual(result["usage"]["paired"], 3)
        self.assertCountEqual(requested, [row[:3] for row in ROWS[2:5]])
        a = self.base / "ready/answers.jsonl.gz"
        self.assertEqual(a.read_bytes(), (self.base / "again/answers.jsonl.gz").read_bytes())
        self.assertEqual(len(list(raw_answers(a))), 4)
        with self.assertRaisesRegex(ValueError, "No matching original request"):
            audit(self.source, a, [self.args.cache])
        self.assertEqual(list(replay(a, self.source, self.source.rows)), self.ids)
        self.args.cache = self.base / "after-update.sqlite"
        self.args.reuse_answers = [a]
        with self.cache() as c:
            with patch("pos.cache.ask") as rpc:
                self.assertEqual(full.run(c, self.source, {}, self.args), {})
                rpc.assert_not_called()
            full.save(c, self.source, {}, self.base / "imported")
            self.assertEqual(a.read_bytes(), (self.base / "imported/answers.jsonl.gz").read_bytes())

    def test_failure_isolated_and_only_explicit_retry_can_send_it(self):
        self.args.jobs = 1
        self.args.limit = 4
        self.source = Source([ROWS[4]])
        usage = {"prompt_tokens": 1, "completion_tokens": 1}
        with patch("pos.cache.ask", side_effect=[("{}", "stop", usage), (pack(one()), "stop", usage)]) as rpc:
            with self.cache() as c:
                self.assertEqual(full.run(c, self.source, {}, self.args)["invalid"], 1)
                self.assertFalse(full.run(c, self.source, {}, self.args))
                self.assertEqual(full.save(c, self.source, {}, self.base / "partial", partial=True)["unavailable"], 1)
                self.args.retry_failed = True
                self.assertEqual(full.run(c, self.source, {}, self.args)["valid"], 1)
                self.assertEqual(rpc.call_count, 2)
                self.assertEqual(c.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 2)
                full.save(c, self.source, {}, self.base / "ready")
        a = self.base / "ready/answers.jsonl.gz"
        totals = audit(self.source, a, [self.args.cache])["totals"]
        self.assertEqual(totals["attempts"], 2)
        self.assertEqual(totals["retried_entries"], 1)
        self.assertEqual(totals["verified"], 1)
        self.assertEqual(totals["distinct_spellings"], 1)
        with self.assertRaisesRegex(ValueError, "Duplicate completed"):
            audit(self.source, a, [self.args.cache, self.args.cache])
        with self.cache() as c, c.db:
            c.db.execute("UPDATE attempts SET raw = '{}' WHERE state = 'done'")
        with self.assertRaisesRegex(ValueError, "differs"):
            audit(self.source, a, [self.args.cache])
        with self.cache() as c, c.db:
            c.db.execute("UPDATE attempts SET input = replace(input, '苹果', '蘋果')")
        with self.assertRaisesRegex(ValueError, "both original"):
            audit(self.source, a, [self.args.cache])

    def test_length_recovery_keeps_the_input_and_hash_of_both_attempts(self):
        self.source = Source([ROWS[4]])
        usage = {"prompt_tokens": 20, "completion_tokens": 100}
        with patch("pos.cache.ask", side_effect=[('{"1":[', "length", usage),
                                                 (pack(one()), "stop", usage)]) as rpc, self.cache() as c:
            self.assertEqual(full.run(c, self.source, {}, self.args)["invalid"], 1)
            self.source = Source([ROWS[4], ROWS[0]])
            self.args.failures_only = True
            with self.assertRaisesRegex(ValueError, "retry-failed"):
                full.run(c, self.source, {}, self.args)
            self.args.retry_failed = True
            self.assertEqual(full.run(c, self.source, {}, self.args)["valid"], 1)
            self.assertFalse(full.run(c, self.source, {}, self.args))
            self.assertEqual(rpc.call_count, 2)
            first, retry = rpc.call_args_list
            self.assertEqual(first.args[2], retry.args[2])
            self.assertNotEqual(first.args[3], retry.args[3])
            self.assertEqual(retry.args[3], paired.grammar(first.args[2], limit=1))
            rows = c.db.execute("SELECT input,request_hash FROM attempts ORDER BY attempt").fetchall()
            self.assertEqual([full.request_grammar(json.loads(x), h)[1] for x, h in rows], ["bounded", "single"])
            report = full.save(c, self.source, {}, self.base / "retry", partial=True)
            self.assertEqual(report["usage"]["text_grammar_single"], 1)
            self.assertEqual(report["unavailable"], 1)

    def test_offline_recheck_recovers_complete_output_and_keeps_original_error(self):
        self.source = Source([ROWS[4]])
        self.args.jobs = 1
        answer = one()
        answer["details"][0][7] = "我喜欢　~。"
        with patch("pos.cache.ask", return_value=(pack(answer), "stop",
                   {"prompt_tokens": 1, "completion_tokens": 1})) as rpc, self.cache() as c:
            with patch("pos.paired.decode", side_effect=ValueError("old error")):
                full.run(c, self.source, {}, self.args)
            with self.assertRaisesRegex(ValueError, "offline"):
                full.recheck(c, self.source)
            self.args.limit = 0
            self.assertEqual(full.recheck(c, self.source), {"recovered": 1})
            self.assertEqual(full.recheck(c, self.source), {})
            self.assertEqual(c.db.execute("SELECT state,error,raw FROM attempts").fetchall(),
                             [("done", "old error", pack(answer))])
            full.save(c, self.source, {}, self.base / "verified")
            a = self.base / "verified/answers.jsonl.gz"
            self.assertEqual(audit(self.source, a, [self.args.cache])["totals"]["revalidated_offline"], 1)
            self.assertEqual(rpc.call_count, 1)

    def test_paired_replay_never_silently_fills_in_missing_surnames(self):
        path = self.base / "without-surname.jsonl"
        rows = [pack({"id": k, "answer": one()}) for k in self.ids if k != self.ids[2]]
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        self.assertNotIn(self.ids[2], replay(path, self.source))
        with self.assertRaisesRegex(ValueError, "Missing paired answer"):
            scoped_answers(path, self.source, "all")
        self.assertEqual(len(scoped_answers(path, self.source, "available")), 3)
        with self.assertRaisesRegex(ValueError, "Unknown answer scope"):
            scoped_answers(path, self.source, "other")

    def test_both_spellings_find_one_record_and_distinct_readings_survive(self):
        path = self.base / "answers.jsonl"
        rows = [pack({"id": k, "answer": one()}) for k in self.ids if k != self.ids[2]]
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        found = lookup(self.source, path, ["苹果", "蘋果", "行"])
        self.assertEqual([r["id"] for r in found], [self.ids[3], *self.ids[:2]])
        display(found[0])
        self.assertIn("蘋果 | 苹果 [ping2 guo3]", self.out.getvalue())
        self.assertEqual(lookup(self.source, path, ["行"], "xing2"), [found[-1]])
        evidence = {self.ids[3]: {"gsd_upos": {"VERB": 3, "NOUN": 2}}}
        apple, = lookup(self.source, path, ["蘋果", "苹果"], evidence=evidence)
        self.assertEqual(apple["observations"], evidence[apple["id"]])
        self.assertIn({"kind": "gsd_pos", "value": "VERB", "n": 3}, apple["checks"])
        self.assertEqual(found[0]["observations"], {})
        display(apple)
        self.assertIn("UD GSD · NOUN × 2 · VERB × 3", self.out.getvalue())
        with self.assertRaisesRegex(ValueError, "No matching"):
            lookup(self.source, path, ["行"], "Xing2")
        with self.assertRaisesRegex(ValueError, "Missing answers"):
            lookup(self.source, path, ["丁"])

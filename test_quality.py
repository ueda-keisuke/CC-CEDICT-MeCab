import copy
import unittest
from unittest.mock import patch

from pos.annotation import as_entry, entry_id
from pos.enrich import STRINGS
from pos.quality import count_fields, curate, project_units, reviewed, screen, totals, usage_notes
from pos.source import Source


class PublicationTest(unittest.TestCase):
    def row(self):
        entry = as_entry(("手推車", "手推车", "shou3 tui1 che1", "handcart/"))
        detail = dict.fromkeys(STRINGS, "")
        detail.update(zh="用手推动的小车", example="手推车坏了。", collocation="推手推车",
                      classifier="辆", synonym="小推车")
        return {"entry": entry, "id": entry_id(entry), "checks": [],
                "generated": [{"part": 1, "issues": [], "detail": detail}],
                "segmentation": {"cuts": [1], "surface": "手 推車", "blocked": False}}

    def test_same_cuts_on_both_forms(self):
        row = self.row()
        result = screen(row)
        self.assertEqual(result["segmentation"]["simplified"], "手 推车")
        self.assertEqual(result["segmentation"]["traditional"], "手 推車")
        self.assertEqual(result["generated"], row["generated"])
        self.assertNotIn("simplified", row["segmentation"])
        with self.assertRaises(ValueError):
            project_units(row["entry"], {"surface": "手推 車", "cuts": [1]})

    def test_only_affected_fields_are_withheld(self):
        row = self.row()
        row["generated"][0]["detail"].update(example="]}]</think>手推车。", synonym="手推車")
        original = copy.deepcopy(row)
        output = screen(row)
        self.assertEqual(row, original)
        item, = output["generated"]
        self.assertEqual(item["detail"]["classifier"], "辆")
        self.assertEqual(item["detail"]["synonym"], "")
        self.assertEqual(item["detail"]["example"], "")
        self.assertEqual(item["pending_fields"]["example"]["value"], "]}]</think>手推车。")
        self.assertEqual({x["kind"] for x in output["checks"]}, {"self_synonym", "format_in_text"})
        counts = totals()
        count_fields(counts, output)
        self.assertEqual(counts["shown"]["classifier"], 1)
        self.assertEqual(counts["withheld"], {"synonym": 1, "example": 1})

    def test_conflicts_and_foreign_fragments(self):
        for text in ("他已装好手推车（。", "%s手推车坏了。", "修理手推车 before dinner。",
                     "他有手推车手推车。"):
            row = self.row()
            row["generated"][0]["detail"].update(example=text, synonym="车", antonym="车")
            item, = screen(row)["generated"]
            self.assertEqual(set(item["pending_fields"]), {"example", "synonym", "antonym"})
        row = self.row()
        row["entry"].update(traditional="Mac", simplified="Mac")
        row.pop("segmentation")
        row["generated"][0]["detail"].update(example="我用Mac工作。")
        self.assertEqual(screen(row)["generated"][0]["detail"]["example"], "我用Mac工作。")

    def test_reviewed_use_does_not_remove_another_part_or_a_new_answer(self):
        row = self.row()
        row["entry"]["parts"]["2"] = "handcart"
        row["generated"][0].update(tag="NOUN.COMMON", form="WORD")
        row["generated"].append({**row["generated"][0], "part": 2})
        row["pos"] = {"analyses": [{"tag": "NOUN.COMMON", "form": "WORD", "parts": [1, 2]}],
                      "notes": [], "review": [], "unresolved": []}
        decision = (1, "NOUN.COMMON", "WORD", "analysis", "用手推动的小车")
        with patch("pos.quality.reviewed", return_value={row["id"]: {decision: "確認待ち"}}):
            result = screen(curate(row))
            self.assertEqual(result["pos"]["analyses"][0]["parts"], [2])
            self.assertEqual(result["pos"]["unresolved"], [1])
            self.assertEqual(result["pending_uses"][0]["reason"], "確認待ち")
            self.assertEqual(len(row["generated"]), 2)
            row["generated"][0]["detail"]["zh"] = "小推车"
            self.assertEqual(curate(row), row)

    def test_suspect_text_and_edited_values_remain_recoverable(self):
        row = self.row()
        item = row["generated"][0]
        item.update(tag="NOUN.COMMON", form="WORD")
        item["detail"].update(zh="一种车，相当于", antonym="暂无")
        key = (1, "NOUN.COMMON", "WORD", "example", "手推车坏了。")
        with patch("pos.quality.reviewed", return_value={row["id"]: {key: "確認待ち"}}):
            output = screen(row)["generated"][0]
            self.assertEqual(output["pending_fields"]["example"]["note"], "確認待ち")
            self.assertEqual(output["pending_fields"]["zh"]["reason"], "incomplete_paraphrase")
            self.assertEqual(output["pending_fields"]["antonym"]["reason"], "empty_relation")
            self.assertEqual(output["detail"]["classifier"], "辆")
        for gloss in ("手指", "一个，不定指或泛指", "一种植物的俗称"):
            item["detail"]["zh"] = gloss
            self.assertEqual(screen(row)["generated"][0]["detail"]["zh"], gloss)

    def test_reviewed_ids_and_part_numbers(self):
        source = Source.bundled()
        for key, decisions in reviewed().items():
            entry = as_entry(source.rows[key])
            for n, *_ in decisions:
                self.assertIn(str(n), entry["parts"])
        for key, notes in usage_notes().items():
            entry = as_entry(source.rows[key])
            for n, note in notes.items():
                self.assertIn(n, entry["parts"])
                for field in ("traditional", "simplified", "pinyin"):
                    self.assertEqual(entry[field], note[field])

    def test_label_instead_of_a_paraphrase_quarantines_shifted_text_only(self):
        row = self.row()
        row["generated"][0]["detail"].update(zh="TW")
        item, = screen(row)["generated"]
        self.assertEqual(set(item["pending_fields"]), {"zh", "example", "collocation"})
        self.assertEqual(item["pending_fields"]["example"]["reason"], "misplaced_label")
        self.assertEqual(item["detail"]["classifier"], "辆")
        self.assertEqual(item["detail"]["synonym"], "小推车")

    def test_truncated_or_non_chinese_paraphrases_and_runaway_examples(self):
        for field, value, issue in (
                ("zh", "原子核在磁场中吸收和释放射频能量而产生信号的物理现象，广泛用于磁", "possible_truncation"),
                ("zh", " handcart", "non_chinese_paraphrase"),
                ("zh", "参见另一词条", "incomplete_paraphrase"),
                ("zh", "山名，藏语意为", "incomplete_paraphrase"),
                ("zh", "加在名词前表示", "incomplete_paraphrase"),
                ("zh", "汉字部首之一，用于", "incomplete_paraphrase"),
                ("example", "他把手推车推到路边手推车。", "repeated_headword"),
                ("example", "手推车搬货、搬货、搬货、路。", "repetition_loop"),
                ("example", "他把手推车推到路边，。", "unfinished_example"),
                ("collocation", "手推車上的手推车", "repeated_headword")):
            with self.subTest(value=value):
                row = self.row()
                row["generated"][0]["detail"][field] = value
                item, = screen(row)["generated"]
                self.assertEqual(item["pending_fields"][field], {"value": value, "reason": issue})
                self.assertEqual(item["detail"][field], "")
        row = self.row()
        row.pop("segmentation")
        row["entry"] = as_entry(("一", "一", "yi1", "one/"))
        row["generated"][0]["detail"].update(zh="数目字，1", example="一个又一个。")
        self.assertEqual(screen(row)["generated"][0]["detail"]["example"], "一个又一个。")
        for text in ("用手表示", "从事写作", "与人不同", "龟的一种", "手指"):
            row["generated"][0]["detail"]["zh"] = text
            self.assertEqual(screen(row)["generated"][0]["detail"]["zh"], text)

    def test_sourced_tag_changes_only_the_target_reading_and_keeps_evidence(self):
        from corpus.train import candidates
        from pos.annotation import features
        row = self.row()
        row.pop("segmentation")
        entry = as_entry(("把", "把", "ba4", "handle/"))
        proposal = {"analyses": [{"tag": "NOUN.CLF.NOM", "form": "WORD", "parts": [1]}],
                    "notes": [], "unresolved": [], "review": []}
        row.update(id=entry_id(entry), entry=entry, pos=proposal)
        fixed = screen(curate(row))
        self.assertEqual(fixed["model_pos"], proposal)
        self.assertEqual(fixed["pending_uses"], row["generated"])
        self.assertFalse(fixed["generated"])
        tags, _ = candidates([], {row["id"]: fixed})
        self.assertEqual(tags[row["id"]], {features("NOUN.COMMON", "WORD")})
        row["entry"]["pinyin"] = "ba3"
        with self.assertRaises(ValueError):
            curate(row)
        row["id"] = entry_id(row["entry"])
        self.assertEqual(curate(row)["pos"], proposal)

    def test_sourced_parts_merge_without_discarding_deferred_judgment(self):
        entry = as_entry(("差事", "差事", "cha4 shi4", "poor/not up to standard/"))
        proposal = {"analyses": [], "notes": [], "unresolved": [1, 2], "review": ["UNCERTAIN"]}
        fixed = curate({"entry": entry, "id": entry_id(entry), "pos": proposal})
        self.assertEqual(fixed["model_pos"], proposal)
        self.assertEqual(fixed["pos"]["analyses"], [{"tag": "ADJ.QUAL", "form": "WORD", "parts": [1, 2]}])
        self.assertEqual(fixed["pos"]["unresolved"], [])
        self.assertEqual(fixed["pos"]["review"], ["UNCERTAIN"])

    def test_editorial_note_preserves_previous_proposal_for_review(self):
        row = self.row()
        row.pop("segmentation")
        row["entry"] = as_entry(("功夫病毒", "功夫病毒", "gong1 fu5 bing4 du2", "kung flu/"))
        row["id"] = entry_id(row["entry"])
        self.assertIn(row["id"], usage_notes())
        clean = screen(row)
        self.assertEqual(clean["generated"], [])
        self.assertEqual(clean["pending_uses"], row["generated"])
        self.assertIn("COVID-19", clean["usage_notes"]["1"]["note"])
        self.assertEqual(clean["entry"], row["entry"])
        row["entry"]["pinyin"] = "wrong"
        with self.assertRaises(ValueError):
            screen(row)

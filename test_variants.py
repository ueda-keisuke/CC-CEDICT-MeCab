import unittest
from unittest.mock import patch

from pos import paired, variants
from pos.source import Source


class VariantTest(unittest.TestCase):
    def test_no_partial_semantics_unilateral_links_or_lookalikes(self):
        rows = ["U+514E\tkSemanticVariant\tU+5154<kMatthews U+4E00",
                "U+5154\tkSemanticVariant\tU+514E",
                "U+4E3C\tkSpecializedSemanticVariant\tU+4E95",
                "U+4E95\tkSpecializedSemanticVariant\tU+4E3C",
                "U+340A\tkSpoofingVariant\tU+340B",
                "U+340B\tkSpoofingVariant\tU+340A"]
        self.assertEqual(variants.reciprocal(rows),
                         {("兎", "兔"): "kSemanticVariant", ("兔", "兎"): "kSemanticVariant"})

    def test_source_and_model_must_agree_on_one_direct_reading(self):
        s = Source([("伱", "伱", "ni3", "old variant of 你[ni3]/"),
                    ("你", "你", "ni3", "you/"), ("妳", "妳", "ni2", "variant of 你[ni3]/")])
        k, dst, _ = s.rows
        evidence = {("伱", "你"): "kSemanticVariant", ("妳", "你"): "kSemanticVariant"}
        self.assertEqual(list(variants.matches(s, evidence)), [(k, dst, "kSemanticVariant")])
        source = paired.decode(s, k, {"check": {"1": ["VARIANT", ""]}, "details": [], "review": []})
        target = {"id": dst, "entry": {"pinyin": "ni3"}, "pos": {"review": [], "analyses": [
            {"tag": "PRON.PERSONAL", "form": "WORD", "parts": [1]}]}}
        records = {k: source, dst: target}
        with patch("pos.paired.verified", return_value={k: ("changed", "kSemanticVariant")}):
            self.assertIsNone(paired.supported_reference(source, records))
        with patch("pos.paired.verified", return_value={k: (dst, "kSemanticVariant")}):
            result = paired.supported_reference(source, records)
            self.assertEqual((result["basis"], result["tag"]), ("unihan_variant", "PRON.PERSONAL"))
            self.assertEqual(source["pos"]["unresolved"], [1])
            target["pos"]["review"] = ["UNCERTAIN"]
            self.assertIsNone(paired.supported_reference(source, records))
            target["pos"]["review"] = []
            source["editorial"]["1"]["proposal"] = "NOUN.COMMON"
            self.assertIsNone(paired.supported_reference(source, records))

    def test_shipped_checks_match_source_entries(self):
        source = Source.bundled()
        checked = variants.verified()
        self.assertTrue(checked)
        for key, (target, _) in checked.items():
            self.assertEqual(source.rows[key][2], source.rows[target][2])
            self.assertEqual(source.redirects(key)["1"], {"state": "linked", "path": [target]})
            self.assertEqual(len(source.rows[key][0]), 1)

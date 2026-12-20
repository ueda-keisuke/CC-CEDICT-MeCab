import json
import unittest

from pos.annotation import INVENTORY, entry_id, features, parse_entry, schema, system_prompt, validate


def example(gloss):
    return parse_entry(f"詞 词 [ci2] /{gloss}/")


def candidate(tag="NOUN.COMMON", form="WORD", parts=(1,)):
    return {"tag": tag, "form": form, "parts": list(parts)}


def answer(*analyses, notes=(), unresolved=(), review=()):
    return {"analyses": list(analyses), "notes": list(notes),
            "unresolved": list(unresolved), "review": list(review)}


class AnnotationTest(unittest.TestCase):
    def test_spellings_pinyin_and_parts(self):
        entry = parse_entry("研究 研究 [yan2 jiu1] /research/a study/CL:項|项[xiang4]/to research/")
        self.assertEqual(entry["parts"]["3"], "CL:項|项[xiang4]")
        self.assertEqual(example("a; b/c")["parts"], {"1": "a; b", "2": "c"})
        self.assertEqual(entry_id(entry), entry_id(dict(reversed(list(entry.items())))))
        self.assertNotEqual(entry_id(entry), entry_id(dict(entry, pinyin="Yan2 jiu1")))
        self.assertNotEqual(entry_id(example("a")), entry_id(example("b")))
        with self.assertRaises(ValueError):
            example("a//b")

    def test_inventory(self):
        tags = INVENTORY["tags"]
        self.assertEqual({t.split(".")[0] for t in tags}, set(
            "ADJ ADP ADV AUX CCONJ DET INTJ NOUN NUM PART PRON PROPN PUNCT SCONJ SYM VERB X".split()
        ))
        prop = schema()["properties"]["analyses"]["items"]["properties"]
        self.assertEqual(prop["tag"]["enum"], list(tags))
        self.assertEqual(prop["form"]["enum"], list(INVENTORY["forms"]))
        for tag in tags:
            self.assertIn(tag + ": ", system_prompt())
            for field in tag.split("."):
                self.assertRegex(field, r"^[A-Z]+$")
            self.assertLessEqual(len(tag.split(".")), 3)
        self.assertEqual(features("NOUN.CLF.EVENT", "WORD"), ("NOUN", "CLF", "EVENT", "WORD"))
        self.assertEqual(features("VERB.MAIN", "SEP"), ("VERB", "MAIN", "*", "SEP"))
        self.assertEqual(features("SYM", "WORD"), ("SYM", "*", "*", "WORD"))

    def test_examples_are_valid_and_from_source(self):
        prompt = system_prompt()
        self.assertNotIn("{{", prompt)
        pairs = prompt.split("## Worked examples\n")[1].strip().split("\n\n")
        with open("cedict_ts.u8", encoding="utf-8") as stream:
            raw = set(stream.read().splitlines())
        for pair in pairs:
            entry, result = map(json.loads, pair.splitlines())
            gloss = "/".join(entry["parts"].values())
            self.assertIn("{traditional} {simplified} [{pinyin}]".format(**entry)
                          + f" /{gloss}/", raw)
            validate(entry, result)

    def test_coverage_and_types(self):
        entry = example("word/to phrase")
        noun, verb = candidate(), candidate("VERB.MAIN", parts=[2])
        validate(entry, answer(noun, verb))
        validate(entry, answer(noun, candidate("VERB.MAIN", parts=[1, 2])))
        for invalid in [
            answer(noun), answer(noun, noun, verb), answer(verb, notes=[1]),
            answer(noun, unresolved=[2]), answer(noun, verb, unresolved=[1], review=["UNCERTAIN"]),
            answer(noun, verb, review=["NOVEL"]), dict(answer(noun, verb), cost=0),
            answer(dict(noun, reading="ci2"), verb), answer(candidate(parts=[]), verb),
            answer(candidate(parts=[True]), verb), answer(candidate(parts=[1, 1]), verb),
            answer(candidate(parts=[1, 2, 3])), answer(candidate("NOUN", parts=[1, 2])),
            answer(candidate("NOUN.COMMON", "SEP"), verb),
            answer(candidate("X.AFFIX", "BOUND"), verb),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate(entry, invalid)

    def test_gloss_guards(self):
        validate(example("apple (CL:個|个[ge4])"), answer(candidate()))
        validate(example("also written as"), answer(candidate("VERB.MAIN")))
        validate(example("word/CL:個|个[ge4]"), answer(candidate(), notes=[2]))
        validate(example("see 詞|词[ci2]"), answer(unresolved=[1], review=["REFERENCE"]))
        validate(example("used in 詞典|词典[ci2 dian3]"), answer(candidate("X.MORPH", "BOUND")))
        for gloss in ("CL:個|个[ge4]", "also pr. [ci5]", "Taiwan pr. [ci5]",
                      "(bound form) word", "used in 詞典|词典[ci2 dian3]",
                      "variant of 詞|词[ci2]", "see 詞|词[ci2]"):
            with self.subTest(gloss=gloss), self.assertRaises(ValueError):
                validate(example(gloss), answer(candidate()))

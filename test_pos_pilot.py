import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pos import by_part, local
from pos.annotation import HERE, INVENTORY, allowed_forms, entry_id, features, parse_entry, system_prompt
from pos.pilot import cases, compare, contrast_coverage, export, predictions, preview
from pos.review import disagreements


class PilotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.samples = cases()

    def test_sample_and_prompt_are_disjoint(self):
        self.assertEqual(len(self.samples), 100)
        self.assertEqual(sum(c["group"] == "sample" for c in self.samples.values()), 20)
        examples = system_prompt().split("## Worked examples\n")[1].strip().split("\n\n")
        for example in examples:
            self.assertNotIn(entry_id(json.loads(example.splitlines()[0])), self.samples)
        lines = system_prompt("by_part.md").split("Examples:\n")[1].splitlines()
        self.assertEqual(len(lines) % 2, 0)
        for source, result in zip(lines[::2], lines[1::2]):
            raw = re.sub(r" (\d+)\. ", lambda m: " /" if m[1] == "1" else "/", source)
            entry = parse_entry(raw + "/")
            self.assertNotIn(entry_id(entry), self.samples)
            by_part.normalize(entry, json.loads(result))

    def test_selection_on_verified_snapshots(self):
        # Recompute the same frozen draw for each upstream version we have checked.
        source = (HERE.parent / "cedict_ts.u8").read_text(encoding="utf-8")
        versions = ("2026-12-20T08:26:29Z", "2026-12-21T04:22:23Z")
        if not any(f"#! date={date}\n" in source for date in versions):
            self.skipTest("selection is pinned to the verified CC-CEDICT releases")
        pool = {line for line in source.splitlines() if line and not line.startswith("#")}
        excluded = set()
        for pair in system_prompt().split("## Worked examples\n")[1].strip().split("\n\n"):
            entry = json.loads(pair.splitlines()[0])
            gloss = "/".join(entry["parts"].values())
            self.assertIn("{traditional} {simplified} [{pinyin}]".format(**entry)
                          + f" /{gloss}/", pool)
            excluded.add(entry["traditional"])
        keyed = system_prompt("by_part.md").split("Examples:\n")[1].splitlines()
        for line in keyed[::2]:
            raw = re.sub(r" (\d+)\. ", lambda m: " /" if m[1] == "1" else "/", line)
            self.assertIn(raw + "/", pool)
            excluded.add(raw.split(" ")[0])
        selected = []
        for case in self.samples.values():
            if case["group"] == "sample":
                selected.append(case["source"])
            else:
                pool.remove(case["source"])
        pool = (line for line in pool if line.split(" ")[0] not in excluded)
        self.assertEqual(selected, sorted(pool, key=lambda line: hashlib.sha256(
            ("zh-lex-1\n" + line).encode()).digest())[:20])

    def test_export_hides_answers(self):
        directory = self.root / "requests"
        export(self.samples, directory)
        with self.assertRaises(FileExistsError):
            export(self.samples, directory)
        with (directory / "inputs.jsonl").open(encoding="utf-8") as stream:
            inputs = [json.loads(line) for line in stream]
        self.assertEqual(len(inputs), len(self.samples))
        for row in inputs:
            self.assertEqual(set(row), {"id", "input"})
            self.assertEqual(row["input"], parse_entry(self.samples[row["id"]]["source"]))
        self.assertNotIn("{{inventory}}", (directory / "system.txt").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((directory / "schema.json").read_text())["type"], "object")

    def test_keyed_export_and_reassembly(self):
        directory = self.root / "parts"
        self.assertEqual(export(self.samples, directory, keyed=True), 93)
        self.assertEqual((directory / "system.txt").read_text(encoding="utf-8"),
                         system_prompt("by_part.md"))
        path = self.root / "answers.jsonl"
        with (directory / "inputs.jsonl").open(encoding="utf-8") as requests, path.open(
            "w", encoding="utf-8"
        ) as out:
            for line in requests:
                row = json.loads(line)
                expected = self.samples[row["id"]]["expected"]
                numbers = row["input"]["parts"]
                self.assertEqual(row["schema"]["required"], [*numbers, "review"])
                answer = {"review": [r for r in expected["review"] if r != "REFERENCE"]}
                for n in numbers:
                    answer[n] = [{"tag": a["tag"], "form": a["form"]}
                                 for a in expected["analyses"] if int(n) in a["parts"]]
                    if int(n) in expected["unresolved"]:
                        answer[n] = [{"tag": "DEFER", "form": "WORD"}]
                print(json.dumps({"id": row["id"], "answer": answer}), file=out)
        answers = predictions(self.samples, path, keyed=True)
        self.assertEqual(compare(self.samples, answers)["differences"], [])

    def test_keyed_rules_and_evidence(self):
        entry = parse_entry("例 例 [li4] /example/CL:個|个[ge4]/also written 例如/")
        self.assertEqual(list(by_part.request(entry)[0]["parts"]), ["1", "3"])
        noun = {"tag": "NOUN.COMMON", "form": "WORD"}
        note = {"tag": "NOTE", "form": "WORD"}
        response = {"1": [noun], "3": [note], "review": []}
        self.assertEqual(by_part.normalize(entry, response)["notes"], [2, 3])
        for invalid in [dict(response, **{"2": [noun]}), {"review": []},
                        dict(response, **{"1": [note]}), dict(response, **{"1": []}),
                        dict(response, **{"1": [noun, noun]}),
                        dict(response, **{"3": [noun, note]}),
                        dict(response, review=["REFERENCE"])]:
            with self.assertRaises(ValueError):
                by_part.normalize(entry, invalid)
        for gloss in ("also written as", "see you next time", "used in old names"):
            self.assertIsNotNone(by_part.request(parse_entry(f"例 例 [li4] /{gloss}/")))
        for gloss in ("classifier for animals", "(idiom) an example", "(bound form) narrow"):
            with self.assertRaises(ValueError):
                by_part.normalize(parse_entry(f"例 例 [li4] /{gloss}/"),
                                  {"1": [noun], "review": []})
        with self.assertRaises(ValueError):
            by_part.normalize(parse_entry("隘 隘 [ai4] /(bound form) narrow/"),
                              {"1": [{"tag": "X.MORPH", "form": "BOUND"}], "review": []})

    def test_decoder_options_match_local_constraints(self):
        schema = by_part.candidate_schema("test", False)
        options = {(tag, form) for branch in schema["anyOf"]
                   for tag in branch["properties"]["tag"]["enum"]
                   for form in branch["properties"]["form"]["enum"]}
        for tag in INVENTORY["tags"]:
            for form in INVENTORY["forms"]:
                try:
                    features(tag, form)
                    permitted = True
                except ValueError:
                    permitted = False
                self.assertEqual((tag, form) in options, permitted, (tag, form))
        self.assertNotIn(("NOUN.COMMON.ORG", "SUFFIX"), options)
        self.assertIn(("X.AFFIX", "SUFFIX"), options)
        self.assertNotIn(("X.FIXED", "BOUND"), options)

    @patch("pos.local.ask")
    def test_local_runner_counts_rejections(self, ask):
        items = {key: c for key, c in self.samples.items()
                 if c["source"].startswith(("觀 观 [Guan4]", "北京 ", "研究 ", "銀行 "))}
        answer = '{"1":[{"tag":"PROPN.NAME.PLACE","form":"WORD"}],"review":[]}'
        tokens = {"prompt_tokens": 10, "completion_tokens": 5}
        ask.side_effect = [("{}", "stop", tokens), (answer, "stop", tokens),
                           ("{}", "length", tokens)]
        with redirect_stdout(io.StringIO()):
            report, _ = local.run(items, self.root / "unused.sock", self.root / "run", True)
        self.assertEqual(report["total"], 4)
        self.assertEqual(report["valid"], 2)
        self.assertEqual(len(report["errors"]), 2)
        self.assertEqual(report["usage"]["rule_only"], 1)
        self.assertEqual(report["usage"]["calls"], 3)
        self.assertEqual(report["usage"]["completion_tokens"], 15)
        self.assertEqual(report["scores_on_valid_calls"]["candidate"]["exact"], 1)
        self.assertEqual(report["comparison_of_valid"]["scores"]["candidate"]["exact"], 2)
        for call in ask.call_args_list:
            self.assertEqual(set(call.args[2]), {"traditional", "simplified", "pinyin", "parts"})

    def test_batch_integrity_and_scoring(self):
        path = self.root / "results.jsonl"
        rows = [json.dumps({"id": k, "answer": v["expected"]}) for k, v in self.samples.items()]
        for invalid in [rows[1:], rows + rows[:1], rows + ['{"id":"other","answer":{}}'],
                        ['{"id":"a","id":"b","answer":{}}'], ["not json"]]:
            path.write_text("\n".join(invalid), encoding="utf-8")
            with self.assertRaises(ValueError):
                predictions(self.samples, path)
        path.write_text("\n".join(reversed(rows)), encoding="utf-8")
        answers = predictions(self.samples, path)
        for result in answers.values():
            result["analyses"].reverse()
        same = compare(self.samples, answers)
        self.assertEqual(same["differences"], [])
        self.assertEqual(same["scores"]["candidate"]["f1"], 1)
        key = next(k for k, c in self.samples.items() if c["source"].startswith("研究 "))
        answers[key]["analyses"][0]["tag"] = "ADJ.QUAL"
        changed = compare(self.samples, answers)
        self.assertEqual(changed["scores"]["candidate"]["exact"], 99)
        self.assertEqual(changed["differences"][0]["id"], key)
        self.assertLess(changed["scores"]["upos"]["recall"], 1)

    def test_disagreements_omit_shared_choices_and_hide_references(self):
        runs = [predictions(self.samples, HERE / "results" / name, keyed=True)
                for name in ("single.jsonl", "five-forward.jsonl", "five-reverse.jsonl")]
        blind = {k: {"source": v["source"]} for k, v in self.samples.items()}
        self.assertEqual(list(disagreements(blind, [runs[0], runs[0]])), [])
        changes = list(disagreements(blind, runs))
        self.assertEqual(len(changes), 21)
        self.assertEqual(len(list(disagreements(blind, runs[1:]))), 17)
        locative = next(row for row in changes if row[1].startswith("在 "))
        self.assertEqual(locative[2:], ["ADP.PREP/WORD", "-", "ADP.PREP/WORD"])

    def test_separable_verb_probe_is_separate_from_examples_and_pilot(self):
        with (HERE / "results/verbs.tsv").open(encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        self.assertEqual(Counter(row["expected"] for row in rows), {"SEP": 10, "WORD": 10})
        words = {parse_entry(c["source"])["traditional"] for c in self.samples.values()}
        prompt = system_prompt("by_part.md")
        for row in rows:
            word = parse_entry(row["source"])["traditional"]
            self.assertNotIn(word, words)
            self.assertNotIn(word, prompt)
            words.add(word)
            if row["expected"] == "SEP":
                self.assertEqual(row["example"], "了".join(word))
        self.assertEqual([sum(row[k] == row["expected"] for row in rows)
                          for k in ("before", "after")], [16, 17])

    def test_group_order_and_output_keys(self):
        requests = {key: (key, {"type": "object"}) for key in "cafedb"}
        forward = list(local.groups(requests, "forward"))
        reverse = list(local.groups(requests, "reverse"))
        self.assertEqual([keys for keys, _ in forward], [list("abcde"), ["f"]])
        self.assertEqual([keys for keys, _ in reverse], [list("edcba"), ["f"]])
        for keys, (inputs, contract) in reverse:
            self.assertEqual(list(inputs.values()), keys)
            self.assertEqual(contract["required"], list(inputs))
            self.assertEqual(list(contract["properties"]), list(inputs))
            raw = json.dumps(dict(reversed(list(inputs.items()))))
            self.assertEqual(local.unpack(raw, "stop", len(keys), True), keys)
        for raw in ['{"A":1}', '{"A":1,"A":2,"B":3}', '{"B":2,"C":3}', '[]']:
            with self.assertRaises(ValueError):
                local.unpack(raw, "stop", 2, True)

    @patch("pos.local.ask")
    def test_grouped_run_validates_individual_records(self, ask):
        items = {k: v for k, v in self.samples.items()
                 if v["source"].startswith(("北京 ", "老師 ", "孔子 "))}
        response = {"C": {"review": [], "1": [{"tag": "NOUN.COMMON", "form": "WORD"}]},
                    "A": {}, "B": {"review": [], "1": [{"tag": "NOUN.TIME", "form": "WORD"}]}}
        ask.return_value = json.dumps(response), "stop", {"prompt_tokens": 5, "completion_tokens": 4}
        with redirect_stdout(io.StringIO()):
            result, answers = local.run(items, self.root / "unused.sock", self.root / "groups",
                                        True, "reverse")
        a, b, c = sorted(items, reverse=True)
        self.assertEqual(result["usage"]["calls"], 1)
        self.assertEqual(set(result["errors"]), {a})
        self.assertEqual(answers[b]["analyses"][0]["tag"], "NOUN.TIME")
        self.assertEqual(answers[c]["analyses"][0]["tag"], "NOUN.COMMON")

    def test_preview(self):
        directory = self.root / "preview"
        preview(self.samples, directory)
        with (directory / "cedict.csv").open(encoding="utf-8") as stream:
            rows = list(csv.reader(stream, strict=True))
        self.assertTrue(all(len(row) == 12 for row in rows))
        self.assertEqual({r[4] for r in rows if r[0] == "研究"}, {"VERB", "NOUN"})
        self.assertEqual({r[8] for r in rows if r[0] == "行"}, {"hang2", "heng2", "xing2"})
        self.assertEqual({r[4] for r in rows if r[0] == "孙吴"}, {"*"})
        four = defaultdict(set)
        for row in rows:
            four[(row[0], *row[4:8])].add(row[8])
        self.assertEqual(four["觀", "NOUN", "COMMON", "*", "WORD"], {"guan1", "guan4"})

    def test_preview_model_answers_without_label_fallback(self):
        answers = predictions(self.samples, HERE / "results/single.jsonl", keyed=True)
        directory = self.root / "predicted"
        preview(self.samples, directory, answers)
        with (directory / "cedict.csv").open(encoding="utf-8") as stream:
            rows = list(csv.reader(stream, strict=True))
        self.assertEqual(len(rows), 229)
        self.assertEqual({r[4] for r in rows if r[0] == "學習"}, {"VERB"})
        self.assertEqual({r[4] for r in rows if r[0] == "在"}, {"ADV", "ADP", "VERB"})
        self.assertEqual({r[4] for r in rows if r[0] == "孙吴"}, {"*"})

    def test_pos_ids_cover_inventory_and_prefer_specific_tags(self):
        rules = (HERE / "pos-id.def").read_text(encoding="utf-8").splitlines()
        self.assertEqual(rules[-1], "* 1")
        pairs = [line.split() for line in rules[:-1]]
        self.assertEqual(len(pairs), len(INVENTORY["tags"]))
        self.assertEqual({int(n) for _, n in pairs}, set(range(2, 60)))
        tags = [pattern.replace(",", ".") for pattern, _ in pairs]
        self.assertEqual(set(tags), set(INVENTORY["tags"]))
        for i, tag in enumerate(tags):
            self.assertFalse(any(tag.startswith(t + ".") for t in tags[:i]))

    def test_contrasts_require_the_correct_reading_and_role(self):
        proposals = {key: c["expected"] for key, c in self.samples.items()}
        coverage = contrast_coverage(self.samples, proposals)
        self.assertEqual(coverage, {"retained": 40, "total": 40, "missing": []})
        del proposals[next(k for k, c in self.samples.items()
                           if c["source"].startswith("觀 观 [guan1]"))]
        missing = contrast_coverage(self.samples, proposals)["missing"]
        self.assertEqual(len(missing), 2)
        self.assertEqual({item["pinyin"] for item in missing}, {"guan1"})

    @unittest.skipUnless(shutil.which("mecab") and shutil.which("mecab-dict-index"),
                         "set PATH to the MeCab CLI and dictionary compiler to run")
    def test_compiled_dictionary_roundtrip(self):
        model = predictions(self.samples, HERE / "results/single.jsonl", keyed=True)
        for name, answers in [("provisional", None), ("model", model)]:
            with self.subTest(name=name):
                directory = self.root / name
                preview(self.samples, directory, answers)
                self.check_compiled_candidates(directory)
        # Include tags and forms absent from the development set.
        directory = self.root / "all-tags"
        preview(self.samples, directory)
        with (directory / "cedict.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            for tag in INVENTORY["tags"]:
                for form in allowed_forms(tag):
                    writer.writerow(["詞", 0, 0, -400, *features(tag, form), "ci2", "詞", "词", "word/"])
        self.check_compiled_candidates(directory)

    def check_compiled_candidates(self, directory):
        rules = (directory / "pos-id.def").read_text(encoding="utf-8").splitlines()
        ids = dict(line.split() for line in rules)
        expected = defaultdict(Counter)
        with (directory / "cedict.csv").open(encoding="utf-8") as stream:
            for row in csv.reader(stream):
                tag = ",".join(f for f in row[4:7] if f != "*") or "*"
                expected[row[0]][(ids[tag], *row[4:])] += 1
        subprocess.run(["mecab-dict-index", "-f", "utf-8", "-t", "utf-8"],
                       cwd=directory, capture_output=True, check=True)
        result = subprocess.run(["mecab", "-r", os.devnull, "-d", ".", "-a", "-Olex"],
                                cwd=directory, input="\n".join(expected) + "\n",
                                capture_output=True, encoding="utf-8", check=True)
        chunks = result.stdout.split("EOS\n")
        self.assertEqual(len(chunks), len(expected) + 1)
        for word, chunk in zip(expected, chunks):
            actual = Counter()
            for line in chunk.splitlines():
                surface, posid, raw = line.split("\t", 2)
                if surface == word:
                    actual[(posid, *next(csv.reader([raw], strict=True)))] += 1
            self.assertEqual(actual, expected[word], word)
        unknown = subprocess.run(["mecab", "-r", os.devnull, "-d", ".", "-Olex"], cwd=directory,
                                 input="ZZZZ\n", capture_output=True, encoding="utf-8", check=True)
        self.assertTrue(unknown.stdout.startswith("ZZZZ\t1\t"))

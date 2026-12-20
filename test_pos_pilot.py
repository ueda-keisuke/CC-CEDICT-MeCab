import csv
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from pos.annotation import HERE, entry_id, parse_entry, system_prompt
from pos.pilot import cases, compare, export, predictions, preview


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

    def test_selection_on_original_snapshot(self):
        # Future upstream edits must not move the baseline under a prompt comparison.
        source = (HERE.parent / "cedict_ts.u8").read_text(encoding="utf-8")
        if "#! date=2026-12-20T08:26:29Z\n" not in source:
            self.skipTest("selection is pinned to the 2026-12-20 snapshot")
        pool = {line for line in source.splitlines() if line and not line.startswith("#")}
        excluded = set()
        for pair in system_prompt().split("## Worked examples\n")[1].strip().split("\n\n"):
            entry = json.loads(pair.splitlines()[0])
            gloss = "/".join(entry["parts"].values())
            self.assertIn("{traditional} {simplified} [{pinyin}]".format(**entry)
                          + f" /{gloss}/", pool)
            excluded.add(entry["traditional"])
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
            four[row[0], *row[4:8]].add(row[8])
        self.assertEqual(four["觀", "NOUN", "COMMON", "*", "WORD"], {"guan1", "guan4"})

    @unittest.skipUnless(shutil.which("mecab") and shutil.which("mecab-dict-index"),
                         "set PATH to the MeCab CLI and dictionary compiler to run")
    def test_compiled_dictionary_roundtrip(self):
        directory = self.root / "dic"
        preview(self.samples, directory)
        with (directory / "dicrc").open("a", encoding="utf-8") as stream:
            stream.write("\nnode-format-check = %m\\t%H\\n\nunk-format-check =\n"
                         "bos-format-check =\neos-format-check = EOS\\n\n")
        expected = defaultdict(Counter)
        with (directory / "cedict.csv").open(encoding="utf-8") as stream:
            for row in csv.reader(stream):
                expected[row[0]][tuple(row[4:])] += 1
        subprocess.run(["mecab-dict-index", "-f", "utf-8", "-t", "utf-8"],
                       cwd=directory, capture_output=True, check=True)
        result = subprocess.run(["mecab", "-r", os.devnull, "-d", ".", "-a", "-Ocheck"],
                                cwd=directory, input="\n".join(expected) + "\n",
                                capture_output=True, encoding="utf-8", check=True)
        chunks = result.stdout.split("EOS\n")
        self.assertEqual(len(chunks), len(expected) + 1)
        for word, chunk in zip(expected, chunks):
            actual = Counter()
            for line in chunk.splitlines():
                surface, raw = line.split("\t", 1)
                if surface == word:
                    actual[tuple(next(csv.reader([raw], strict=True)))] += 1
            self.assertEqual(actual, expected[word], word)

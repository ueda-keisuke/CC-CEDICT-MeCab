import csv
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from cedict_to_csv import convert
from corpus.correct import (
    DATA, TRAINING, changes, check, disjoint, load, project, spellings, train, training_examples, weighted,
)
from corpus.prepare import script_tools
from pos.segments import ROOT, decode
from word_context import BOS, EOS, contexts, read, save

TOOLS = ["mecab", "mecab-dict-index", "mecab-cost-train", "mecab-dict-gen"]
SOURCE = """#! entries=5
請 请 [qing3] /please/
把 把 [ba3] /object marker/
門 门 [men2] /door/
把門 把门 [ba3 men2] /to guard the entrance/
打開 打开 [da3 kai1] /to open/
"""


class Corrections(unittest.TestCase):
    def test_surface_groups_do_not_transfer_ambiguous_variants(self):
        vocab = [("門", "门"), ("門", "门"), ("發", "发"), ("髮", "发"), ("票", "票")]
        groups = spellings(vocab)
        self.assertEqual(groups["門"], groups["门"])
        for w in "发發髮票":
            self.assertEqual(groups[w], (w,))
        _, family = script_tools([(a, b, "", "") for a, b in vocab])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check([["門", "票"], ["门", "票"]], groups, set(), family)
        with self.assertRaisesRegex(ValueError, "absent"):
            check([["門票"]], groups, set(), family)

    def test_correction_file_accepts_trailing_punctuation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "edits.txt"
            path.write_text("# context\n\n請 把 門 打開。\n他 今天 去 嗎 ？\n", encoding="utf-8")
            self.assertEqual(load(path), [["請", "把", "門", "打開"], ["他", "今天", "去", "嗎"]])
            for text in ("", "我 你， 他", "。"):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    load(path)

    def test_local_correction_replaces_the_same_family_and_excludes_evaluation_copies(self):
        from cedict_to_csv import read_entries
        vocab = read_entries(io.StringIO(SOURCE)) + [("開", "开", "kai1", "open/")]
        groups = spellings(vocab)
        _, family = script_tools(vocab)
        initial = [["请", "把门"], ["打开"]]
        extra = [["請", "把", "門"]]
        merged, used, n = training_examples(initial, extra, groups, family)
        self.assertEqual(merged, [["打开"], ["請", "把", "門"]])
        self.assertEqual(n, 1)
        self.assertEqual(disjoint([["请", "把", "门"], ["打開"], ["門"]], used, family), [["門"]])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            training_examples(initial, extra + [["请", "把门"]], groups, family)

    def test_lost_correct_spans_count_even_if_other_sentences_improve(self):
        ref = [["请", "把", "门"], ["把门"], ["打开"]]
        before = [["请", "把门"], ["把门"], ["打开"]]
        after = [["请", "把", "门"], ["把", "门"], ["打开"]]
        self.assertEqual(changes(ref, before, after), dict(changed=2, with_losses=1, gained=2, lost=1))

    def test_directional_sparse_costs_round_trip_and_invalid_rows(self):
        pairs = {(("把",), ("門", "门")): -600, (("門", "门"), ("把",)): 110}
        self.assertEqual(weighted(pairs, 0), {})
        self.assertEqual(weighted(pairs, 1000)[("把",), ("門", "门")], -32768)
        ids, matrix = contexts(pairs)
        self.assertEqual(ids["门"], ids["門"])
        self.assertIn(f'{ids["把"]} {ids["门"]} -600\n', matrix)
        self.assertIn(f'{ids["門"]} {ids["把"]} 110\n', matrix)
        self.assertEqual(contexts({}), ({}, "1 1\n0 0 0\n"))
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "pairs.tsv"
            save(model, pairs)
            self.assertEqual(read(model), pairs)
            data = model.read_text(encoding="utf-8")
            for extra in ("把\t門|门\t-1\n", "门\t請\t-2\n", "壹\t甲\t33000\n", "乙\t甲\t0\n"):
                model.write_text(data + extra, encoding="utf-8")
                with self.assertRaises(ValueError):
                    read(model)

    def test_end_marker_is_never_a_surface_or_a_neutral_context(self):
        word = ("这个", "這個")
        pairs = {(word, EOS): -81}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "end.tsv"
            save(path, pairs)
            self.assertEqual(read(path), pairs)
            with self.assertRaisesRegex(ValueError, "exclusive BOS/EOS"):
                contexts(pairs)
            ids, matrix = contexts(pairs, reserve_zero=True)
            self.assertEqual(ids, {"这个": 2, "這個": 2})
            self.assertEqual(matrix, "3 3\n0 0 0\n2 0 -81\n")
            self.assertIn("0 2 -53", contexts({(BOS, word): -53}, reserve_zero=True)[1])
            for invalid in [{(EOS, word): 1}, {(word, ("<EOS>", "它")): 2}, {(BOS, EOS): -1},
                            {(word, BOS): 8}]:
                path.unlink()
                save(path, invalid)
                with self.assertRaises(ValueError):
                    read(path)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs MeCab training tools")
    def test_transfer_only_attested_sentence_endings(self):
        from cedict_to_csv import read_entries
        groups = spellings(read_entries(io.StringIO(SOURCE)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "end"
            rows = [["请", "把门"], ["把", "门", "打开"]]
            with self.assertRaisesRegex(ValueError, "No training sentence"):
                train(path, rows, groups, final_words=["门"])
            costs = train(path, rows, groups, initial_words=["把"], final_words=["把門"])
            self.assertLess(costs[groups["把门"], EOS], 0)
            self.assertLess(costs[BOS, groups["把"]], 0)
            self.assertEqual([a for a, b in costs if b == EOS], [groups["把門"]])

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs MeCab training tools")
    def test_learn_cost_for_a_competing_final_merge_only_when_both_uses_are_attested(self):
        groups = spellings([("十", "十"), ("分", "分"), ("十分", "十分"), ("好", "好"), ("得", "得")])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scores"
            split, merged = ["得", "十", "分"], ["十分", "好"]
            for rows in ([split], [merged], [merged, ["十", "分", "好"]]):
                with self.assertRaisesRegex(ValueError, "No training sentence"):
                    train(path, rows, groups, final_words=["十分"])
            costs = train(path, [split, merged], groups, final_words=["十分"])
            self.assertGreater(costs[groups["十分"], EOS], 0)
            self.assertNotIn((groups["分"], EOS), costs)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS[:2]), "needs the MeCab compiler")
    def test_terminal_cost_reaches_only_eos_or_final_punctuation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("char.def", "dicrc", "unk.def"):
                shutil.copyfile(ROOT / name, root / name)
            (root / "matrix.def").write_text("2 2\n0 0 0\n0 1 0\n1 0 0\n1 1 0\n")
            pairs = {(("這個",), EOS): -810, (BOS, ("人",)): -300}
            with self.assertRaisesRegex(ValueError, "Unknown words"):
                project(root, root / "bad", pairs)
            unk = root / "unk.def"
            unk.write_text(unk.read_text().replace(",0,0,", ",1,1,"))
            with (root / "cedict.csv").open("w", encoding="utf-8", newline="") as f:
                for w in ("這個", "人", "。", "，"):
                    tag = "PUNCT" if w in "。，" else "NOUN"
                    print(f"{w},1,1,-1,{tag},*,*,WORD,*,{w},{w},*", file=f)
            d = root / "out"
            project(root, d, pairs)
            with (d / "cedict.csv").open(encoding="utf-8", newline="") as src:
                rows = list(csv.reader(src))
            data = (d / "matrix.def").read_text().splitlines()[1:]
            costs = {(r, l): int(n) for r, l, n in (line.split() for line in data)}
            right = rows[0][2]
            self.assertEqual(costs[right, "0"], -810)
            self.assertEqual([costs[right, x[1]] for x in rows], [0, 0, -810, 0])
            self.assertEqual(costs["1", "0"], 0)
            left = rows[1][1]
            self.assertEqual(costs["0", left], -300)
            self.assertEqual([costs[x[2], left] for x in rows], [0, 0, -300, 0])

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs MeCab training tools")
    def test_train_sparse_connections_and_transfer_to_the_other_spelling(self):
        from cedict_to_csv import read_entries
        groups = spellings(read_entries(io.StringIO(SOURCE)))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            links = train(root / "train", [["请", "把", "门", "打开"]], groups, cost=5)
            self.assertLess(links[groups["把"], groups["门"]], 0)
            for name, pairs in (("before", {}), ("after", weighted(links, 1.5))):
                path = root / name
                path.mkdir()
                ids, text = contexts(pairs)
                (path / "matrix.def").write_text(text, encoding="utf-8")
                for f in ("dicrc", "unk.def", "char.def"):
                    shutil.copyfile(ROOT / f, path / f)
                with (path / "words.csv").open("w", encoding="utf-8") as out:
                    convert(io.StringIO(SOURCE), out, context_ids=ids)
                subprocess.run(["mecab-dict-index", "-f", "utf-8", "-t", "utf-8"],
                               cwd=path, capture_output=True, check=True)
                result = subprocess.run(["mecab", "-r", os.devnull, "-d", str(path), "-Owakati"],
                                        input="請把門打開\n", encoding="utf-8", capture_output=True, check=True)
                self.assertEqual(result.stdout.split(), ["請", "把門", "打開"] if name == "before"
                                 else ["請", "把", "門", "打開"])

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS[:2]), "needs the MeCab compiler")
    def test_projection_keeps_readings_and_adds_to_existing_asymmetric_contexts(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "base"
            base.mkdir()
            for f in ("dicrc", "unk.def", "char.def"):
                shutil.copyfile(ROOT / f, base / f)
            # Two right IDs of the previous word, three left IDs of the next word.
            (base / "matrix.def").write_text("2 3\n0 0 0\n0 1 10\n0 2 20\n1 0 30\n1 1 40\n1 2 50\n")
            words = [
                ["把", "0", "1", "-400", "VERB", "*", "*", "WORD", "ba3", "把", "把", "hold/"],
                ["把", "0", "0", "-400", "NOUN", "*", "*", "WORD", "ba4", "把", "把", "handle/"],
                ["門", "2", "0", "-400", "NOUN", "*", "*", "WORD", "men2", "門", "门", "door/"],
            ]
            with (base / "cedict.csv").open("w", encoding="utf-8", newline="") as f:
                csv.writer(f, lineterminator="\n").writerows(words)
            new = Path(tmp) / "combined"
            stats = project(base, new, {(("把",), ("門", "门")): -100})
            self.assertEqual(stats["matrix"], [4, 4])
            with (new / "cedict.csv").open(encoding="utf-8", newline="") as f:
                got = list(csv.reader(f))
            for x, y in zip(words, got, strict=True):
                self.assertEqual(x[:1] + x[3:], y[:1] + y[3:])
            cells = (new / "matrix.def").read_text(encoding="utf-8").splitlines()[1:]
            table = {(r, l): int(cost) for r, l, cost in (row.split() for row in cells)}
            self.assertEqual([table[t[2], got[2][1]] for t in got[:2]], [-50, -80])
            self.assertEqual(table[got[2][2], got[0][1]], 0)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS[:2]), "needs the MeCab compiler")
    def test_bundled_dictionary_in_both_contexts(self):
        ref = [row for path in TRAINING for row in load(path)]
        for name in ("dev", "test", "probe"):
            ref.extend(load(DATA / (name + ".txt")))
        ref.extend(load(ROOT / "pos" / "short.txt"))
        ref.extend([["請", "把", "門", "打開"], ["他", "從", "馬", "上", "跳", "下來"],
                    ["他", "馬上", "回來"], ["門", "上", "的", "把手", "壞", "了"]])
        self.assertEqual(decode(ref, True, bundled=True), ref)

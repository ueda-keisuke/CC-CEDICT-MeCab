import csv
import shutil
import tempfile
import unittest
from pathlib import Path

from corpus.compact import compact, identities, read_matrix
from corpus.correct import ROOT, project


class ConnectionTable(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "words"
        self.path.mkdir()

    def test_id_zero_is_reserved_and_equal_columns_merge(self):
        mapping, keep = identities([0, 2, 3, 6, 7], [b"x", b"x", b"y", b"x", b"y"])
        self.assertEqual(keep, [0, 2, 3])
        self.assertEqual(mapping, {0: 0, 2: 1, 3: 2, 6: 1, 7: 2})

    def test_sparse_requires_opt_in_and_rejects_duplicate_or_invalid_cells(self):
        path = self.path / "matrix.def"
        path.write_text("2 3\n1 2 -32768\n")
        self.assertEqual([list(row) for row in read_matrix(path, sparse=True)], [[0, 0, 0], [0, 0, -32768]])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            read_matrix(path)
        for cell in ("1 2 -1", "-1 0 1", "0 1 32768", "2 0 0", "0 3 3"):
            path.write_text(f"2 3\n1 2 -32768\n{cell}\n")
            with self.assertRaises(ValueError):
                read_matrix(path, sparse=True)

    @unittest.skipUnless(shutil.which("mecab-dict-index"), "needs MeCab")
    def test_compiled_equivalence_and_sparse_overlay(self):
        for name in ("dicrc", "char.def"):
            shutil.copyfile(ROOT / name, self.path / name)
        unknown = (ROOT / "unk.def").read_text(encoding="utf-8").replace(",0,0,", ",4,2,")
        (self.path / "unk.def").write_text(unknown, encoding="utf-8")
        with (self.path / "cedict.csv").open("w", encoding="utf-8", newline="") as out:
            for w, l, r in (("門", 3, 1), ("门", 1, 3), ("把", 5, 1)):
                print(f'{w},{l},{r},-400,NOUN,COMMON,*,WORD,*,{w},{w},"a,b/"', file=out)

        def cost(r, l):
            return {0: 0, 1: 500, 2: -3, 3: 500}[r] + {0: 0, 1: 10, 3: 10, 4: -9, 5: 3}[l]

        result = compact(self.path, 5, 6, cost)
        self.assertEqual(result["matrix"], [3, 4])
        self.assertEqual(result["verified_transitions"], 20)
        self.assertEqual(result["uncompressed"], [5, 6])
        with (self.path / "cedict.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
        self.assertEqual([x[1:3] for x in rows], [["1", "1"], ["1", "1"], ["3", "1"]])
        self.assertEqual(rows[0][-1], "a,b/")
        with (self.path / "unk.def").open(encoding="utf-8", newline="") as f:
            self.assertTrue(all(row[1:3] == ["2", "2"] for row in csv.reader(f)))
        table = read_matrix(self.path / "matrix.def", sparse=True)
        self.assertEqual(table[2][2], -12)
        out = self.path.parent / "adapted"
        project(self.path, out, {(("把",), ("門", "门")): -125}, compact=True, sparse=True)
        with (out / "cedict.csv").open(encoding="utf-8", newline="") as f:
            door, other, handle = list(csv.reader(f))
        adapted = read_matrix(out / "matrix.def", sparse=True)
        self.assertEqual(adapted[int(handle[2])][int(other[1])], 385)
        self.assertEqual(adapted[int(door[2])][int(handle[1])], 503)

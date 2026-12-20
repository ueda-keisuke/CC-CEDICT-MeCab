import csv
import gzip
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cedict_to_csv import build, convert
from word_context import contexts, read, save


class ConversionTest(unittest.TestCase):
    def test_candidates_and_csv_escaping(self):
        source = io.StringIO(
            '#! entries=4\n'
            '行 行 [hang2] /line/\n'
            '行 行 [xing2] /to walk/\n'
            '發 发 [fa1] /issue, "send"/\n'
            '髮 发 [fa4] /hair/\n'
        )
        output = io.StringIO()
        self.assertEqual(convert(source, output), (4, 6))
        rows = list(csv.reader(io.StringIO(output.getvalue()), strict=True))
        self.assertTrue(all(len(row) == 12 for row in rows))
        self.assertCountEqual([(r[0], r[8]) for r in rows], [
            ("行", "hang2"), ("行", "xing2"), ("發", "fa1"),
            ("发", "fa1"), ("髮", "fa4"), ("发", "fa4"),
        ])
        self.assertEqual(next(r[11] for r in rows if r[0] == "發"), 'issue, "send"/')
        costs = {r[8]: int(r[3]) for r in rows if r[0] == "行"}
        self.assertLess(costs["xing2"], costs["hang2"])

    def test_malformed_entry_reports_line(self):
        with self.assertRaisesRegex(ValueError, "line 3"):
            convert(io.StringIO("#! entries=1\n\nbad entry\n"), io.StringIO())

    @patch("cedict_to_csv.urlopen")
    def test_failed_update_preserves_source_csv_and_matrix(self, download):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [root / name for name in ("cedict_ts.u8", "cedict.csv", "matrix.def")]
            for path in files:
                path.write_bytes(b"original")
            data = "#! entries=2\n行 行 [hang2] /line/\n".encode()
            download.return_value = io.BytesIO(gzip.compress(data))
            with self.assertRaisesRegex(ValueError, "parsed 1"):
                build(root, update=True)
            for path in files:
                self.assertEqual(path.read_bytes(), b"original")

    def test_custom_and_disabled_connections_rebuild_the_matching_csv_and_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = "#! entries=2\n把 把 [ba3] /to hold/\n門 门 [men2] /door/\n"
            (root / "cedict_ts.u8").write_text(source, encoding="utf-8")
            model = root / "custom.tsv"
            pairs = {(("把",), ("門", "门")): -456}
            save(model, pairs)
            for args in ({"model": model}, {"model": None}, {"model": model, "short": False},
                         {"model": model, "source_order": True}):
                with self.subTest(args=args):
                    self.assertEqual(build(root, **args), (2, 3))
                    ids, matrix = contexts(pairs if args == {"model": model} else {})
                    self.assertEqual((root / "matrix.def").read_text(encoding="utf-8"), matrix)
                    with (root / "cedict.csv").open(encoding="utf-8", newline="") as f:
                        for row in csv.reader(f):
                            self.assertEqual(row[1:3], [str(ids.get(row[0], 0))] * 2)

    def test_snapshot_reproduces_csv(self):
        root = Path(__file__).resolve().parent
        ids, matrix = contexts(read())
        self.assertEqual(matrix, (root / "matrix.def").read_text(encoding="utf-8"))
        with (root / "cedict_ts.u8").open(encoding="utf-8") as src:
            output = io.StringIO()
            convert(src, output, context_ids=ids)
        self.assertEqual(output.getvalue().encode(), (root / "cedict.csv").read_bytes())

import csv
import gzip
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cedict_to_csv import build, convert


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
    def test_failed_update_preserves_both_files(self, download):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [root / "cedict_ts.u8", root / "cedict.csv"]
            for path in files:
                path.write_bytes(b"original")
            data = "#! entries=2\n行 行 [hang2] /line/\n".encode()
            download.return_value = io.BytesIO(gzip.compress(data))
            with self.assertRaisesRegex(ValueError, "parsed 1"):
                build(root, update=True)
            for path in files:
                self.assertEqual(path.read_bytes(), b"original")

    def test_snapshot_reproduces_csv(self):
        root = Path(__file__).resolve().parent
        with (root / "cedict_ts.u8").open(encoding="utf-8") as src:
            output = io.StringIO()
            convert(src, output)
        self.assertEqual(output.getvalue().encode(), (root / "cedict.csv").read_bytes())

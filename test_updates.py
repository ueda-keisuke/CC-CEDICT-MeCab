import gzip
import tempfile
import unittest
from pathlib import Path

from pos.cache import pack
from pos.updates import compare, read_source


class Refresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.old, self.new = base / "old.u8", base / "new.gz"
        common = "行 行 [hang2] /row/\n"
        self.old.write_text("#! entries=3\n" + common + "行 行 [xing2] /to go/\n舊 旧 [jiu4] /old/\n",
                            encoding="utf-8")
        self.new.write_bytes(gzip.compress(("#! entries=3\n蘋果 苹果 [ping2 guo3] /apple/\n"
                                             "行 行 [xing2] /to go/all right/\n" + common).encode()))
        self.before, self.after = base / "before.jsonl", base / "after.jsonl"
        self.first = list(read_source(self.old).rows)
        self.last = list(read_source(self.new).rows)
        self.save(self.before, self.first)
        self.save(self.after, self.last)

    def save(self, path, ids, answer="original"):
        path.write_text("".join(pack(dict(id=k, answer={"1": answer})) + "\n" for k in ids),
                        encoding="utf-8")

    def test_only_new_or_changed_readings_need_an_answer(self):
        row = compare(self.old, self.new)
        self.assertEqual(row["unchanged"], 1)
        self.assertEqual(row["needs_answer"], 2)
        self.assertEqual(row["added"], [dict(id=self.last[0], traditional="蘋果", simplified="苹果",
                                            pinyin="ping2 guo3")])
        self.assertEqual(row["revised"], [dict(id=self.last[1], previous_id=self.first[1],
                                              traditional="行", simplified="行", pinyin="xing2")])
        self.assertEqual([u["id"] for u in row["removed"]], self.first[2:])
        self.assertNotIn("identical_answers", row)

    def test_complete_reuse_in_any_order(self):
        self.save(self.after, reversed(self.last))
        verified = compare(self.old, self.new, (self.before, self.after))
        self.assertEqual(verified["identical_answers"], 1)
        self.save(self.after, self.last, "replacement")
        with self.assertRaisesRegex(ValueError, "Changed answer"):
            compare(self.old, self.new, (self.before, self.after))

    def test_reject_stale_missing_or_duplicate_responses(self):
        for keys in [self.last[:-1], self.first, [*self.last, self.last[0]]]:
            self.save(self.after, keys)
            with self.assertRaises(ValueError):
                compare(self.old, self.new, (self.before, self.after))
        self.save(self.before, self.first[:-1])
        with self.assertRaisesRegex(ValueError, "Previous answers"):
            compare(self.old, self.new, (self.before, self.after))

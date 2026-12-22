"""Check the published files together without model weights, training data or binaries."""

import hashlib
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from corpus.assess import unpack
from corpus.bundle import ATTRIBUTION, CPP_NOTICE, NOTICE, ROOT, SOURCES, check_inputs
from corpus.polyphones import blocks, nodes
from corpus.preferences import CUES, FORMS
from corpus.prepare import sha256
from corpus.release import build, metadata, verify_runtime, version, write_asset
from corpus.train import compile_dictionary
from pos.annotation import INVENTORY, features
from pos.expand import export, observations, raw_answers
from pos.full import from_export
from pos.pilot import unique_fields
from pos.quality import reviewed, screen
from pos.segments import analyze
from pos.source import Source

BASE = ROOT / "pos/results"
REPORTS = ROOT / "corpus/results"


def report(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


class ReleaseAssetTest(unittest.TestCase):
    def test_repeatable_review_report_counts_each_reason_once_per_entry(self):
        kinds = ["short_units", "repeated_headword", "self_synonym", "short_units", "gsd_pos"]
        entry = {"traditional": "行", "pinyin": "hang2"}
        row = {"id": "a", "entry": entry, "pos": {"review": [], "analyses": [{}]},
               "checks": [{"kind": kind} for kind in kinds], "generated": []}
        rows = [row, {**row, "id": "b", "checks": [{"kind": "gsd_pos"}]}]
        with tempfile.TemporaryDirectory() as tmp, patch("pos.expand.join", return_value=rows):
            export(Path(tmp), {}, {}, {})
            queue = report(Path(tmp) / "report.json")["review_queue"]
            self.assertEqual(list(queue.items()), [("entries", 2), ("short_units", 1),
                                                   ("repeated_headword", 1), ("self_synonym", 1),
                                                   ("gsd_pos", 2)])

    def test_version_for_filenames_and_tags(self):
        self.assertEqual((ROOT / "VERSION").read_bytes(), (version() + "\n").encode("ascii"))
        with tempfile.TemporaryDirectory() as tmp, patch("corpus.release.ROOT", Path(tmp)):
            path = Path(tmp) / "VERSION"
            for bad in ("v1.0.0", "0.01.0", "1.2", "../2.1.1", "1.2.3\n2.3.4"):
                path.write_text(bad, encoding="ascii")
                with self.assertRaises(ValueError):
                    version()
            path.write_text("12.0.3\n", encoding="ascii")
            self.assertEqual(version(), "12.0.3")
            with self.assertRaises(FileExistsError):
                build(Path(tmp))

    def test_source_package_has_stable_paths_and_verifiable_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            other = root / "elsewhere"
            other.mkdir()
            payload = dict.fromkeys(SOURCES, b"sample")
            sha = hashlib.sha256(b"sample").hexdigest()
            manifest = {"source_sha256": sha256(ROOT / "cedict_ts.u8"),
                        "source_files": dict.fromkeys(SOURCES, sha), "archive_sha256": sha}
            args = ("source", "2.1.3", "2026-12-21T04:22:23Z", manifest, payload)
            archive = write_asset(root, *args)
            self.assertEqual(archive.read_bytes(), write_asset(other, *args).read_bytes())
            self.assertEqual(archive.name, "cc-cedict-mecab-2.1.3-source.zip")
            dest = root / "source"
            dest.mkdir()
            info = unpack(archive, dest)
            self.assertEqual(info["version"], "2.1.3")
            self.assertEqual(info["input_archive_sha256"], sha)
            self.assertNotIn("archive_sha256", info)
            self.assertEqual(set(info["files"]), {*SOURCES, "VERSION", "LICENSE",
                                                  "UNICODE-LICENSE.txt", "NOTICE.txt"})
            prefix = archive.stem + "/"
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(z.read(prefix + "VERSION"), b"2.1.3\n")
                self.assertIn(b"/releases/tag/v2.1.3", z.read(prefix + "NOTICE.txt"))
                self.assertCountEqual(z.namelist(), [prefix + f for f in (*info["files"], "manifest.json")])
                for name, digest in info["files"].items():
                    self.assertEqual(digest, hashlib.sha256(z.read(prefix + name)).hexdigest())
            self.assertCountEqual((p.name for p in dest.iterdir()), SOURCES)

    def test_reject_wrong_asset_type_or_mismatched_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for prefix in ("cc-cedict-mecab-1.0.0-utf8/", "cc-cedict-mecab-2.0.0-source/", "../"):
                with zipfile.ZipFile(root / "wrong.zip", "w") as z:
                    z.writestr(prefix + "manifest.json", '{"version":"1.0.0"}')
                with self.assertRaises(ValueError):
                    unpack(root / "wrong.zip", root)
            self.assertEqual(list(root.iterdir()), [root / "wrong.zip"])


class PublishedDictionaryTest(unittest.TestCase):
    def test_reviewed_proposals_are_withheld_in_the_released_answers(self):
        source = Source.bundled()
        decisions = reviewed()
        checked = set()
        for key, answer in raw_answers(BASE / "paired.jsonl.gz"):
            if key not in decisions:
                continue
            row = screen({**from_export(source, key, answer), "checks": []})
            actual = {}
            for item in row["generated"]:
                for field, held in item.get("pending_fields", {}).items():
                    if held["reason"] == "reviewed_field":
                        self.assertEqual(item["detail"][field], "")
                        actual[item["part"], item["tag"], item["form"], field, held["value"]] = held["note"]
            for item in row.get("pending_uses", []):
                if "reason" in item:
                    actual[item["part"], item["tag"], item["form"], "analysis",
                           item["detail"]["zh"]] = item["reason"]
            self.assertEqual(actual, decisions[key], source.rows[key][:3])
            checked.add(key)
        self.assertEqual(checked, decisions.keys())

    def test_published_observations_are_only_per_entry_counts(self):
        path = BASE / "evidence.jsonl"
        self.assertEqual(sha256(path), report(BASE / "full.json")["evidence_sha256"])
        source = Source.bundled()
        evidence = observations(path)
        self.assertTrue(evidence.keys() <= source.rows.keys())
        fields = {"teacher", "surfaces", "previous", "next"}
        allowed = fields | {"gsd_upos", "gsd_complements", "gsd_classifiers"}
        tags = set(INVENTORY["tags"])
        upos = {t.split(".")[0] for t in tags}
        for key, counts in evidence.items():
            self.assertTrue(counts and counts.keys() <= allowed)
            for values in counts.values():
                self.assertTrue(values and all(type(n) is int and n > 0 for n in values.values()))
            self.assertTrue(set(counts.get("gsd_upos", {})) <= upos)
            for relation in counts.get("gsd_complements", {}):
                self.assertTrue(set(relation.split("+")) <= {"obj", "iobj", "ccomp", "xcomp"})
            for classifier in counts.get("gsd_classifiers", {}):
                self.assertRegex(classifier, r"^[一-鿿]{1,2}$")
            if fields & counts.keys():
                self.assertEqual(len({sum(counts[f].values()) for f in fields}), 1)
                self.assertTrue(counts["surfaces"].keys() <= set(source.rows[key][:2]))
                self.assertTrue(counts["previous"].keys() <= tags | {"BOS"})
                self.assertTrue(counts["next"].keys() <= tags | {"EOS"})
                for label in counts["teacher"]:
                    features(*label.split(":"))

    def test_one_saved_response_per_source_entry(self):
        source = Source.bundled()
        # raw_answers rejects duplicates as well as malformed or missing IDs.
        answered = {key for key, _ in raw_answers(BASE / "paired.jsonl.gz")}
        self.assertEqual(answered, set(source.rows))
        totals = report(BASE / "receipts.json")["totals"]
        self.assertEqual(len(answered), totals["verified"])
        self.assertEqual(sum(t == s for t, s, *_ in source.rows.values()), totals["same_spelling"])
        self.assertEqual(totals["lexical_parts"] + totals["editorial_parts_sent"]
                         + totals["editorial_parts_preclassified"],
                         report(BASE / "full.json")["coverage"]["source_parts"])

    def test_refresh_used_the_published_answers_for_unchanged_readings(self):
        update = report(BASE / "update.json")
        full = report(BASE / "full.json")
        coverage = full["run"]["coverage"]
        self.assertEqual(update["source_sha256"], sha256(ROOT / "cedict_ts.u8"))
        self.assertEqual(update["answers_sha256"], full["answers_sha256"])
        self.assertIn(update["previous_answers_sha256"], full["run"]["cache_imports"])
        self.assertEqual(update["unchanged"], update["identical_answers"])
        self.assertEqual(update["identical_answers"], coverage["imported"])
        self.assertEqual(update["needs_answer"], coverage["done"])
        self.assertEqual(update["entries"], update["unchanged"] + update["needs_answer"])
        self.assertEqual(update["previous_entries"], update["unchanged"] + coverage["retired"])
        source = Source.bundled()
        changes = [*update["added"], *update["revised"]]
        self.assertEqual(update["needs_answer"], len({row["id"] for row in changes}))
        for row in changes:
            self.assertEqual(source.rows[row["id"]][:3],
                             (row["traditional"], row["simplified"], row["pinyin"]))
        for row in update["revised"]:
            self.assertNotIn(row["previous_id"], source.rows)

    def test_lexical_run_and_training_match_the_archive(self):
        full = report(BASE / "full.json")
        receipt = report(BASE / "receipts.json")
        bundle = report(REPORTS / "bundle.json")
        calibration = report(REPORTS / "calibration.json")
        units = report(REPORTS / "units.json")
        revisions = report(REPORTS / "revisions.json")
        self.assertEqual(full["unavailable"], 0)
        self.assertTrue(receipt["complete"])
        self.assertEqual(receipt["totals"]["verified"], bundle["csv"]["originals"])
        self.assertEqual(receipt["source_entries"], full["coverage"]["entries"])
        self.assertEqual(receipt["totals"]["same_spelling"], bundle["csv"]["identical_spelling"])
        self.assertEqual(receipt["totals"]["distinct_spellings"], bundle["csv"]["distinct_spellings"])
        for data in [receipt, full, bundle]:
            self.assertEqual(data["answers_sha256"], sha256(BASE / "paired.jsonl.gz"))
        self.assertEqual(bundle["lexicon"]["coverage"], full["coverage"])
        self.assertEqual(bundle["source_sha256"], sha256(ROOT / "cedict_ts.u8"))
        self.assertEqual(bundle["annotations_sha256"], revisions["annotations_sha256"])
        check_inputs(calibration, units, bundle)
        self.assertEqual(calibration["scope"], "all")
        self.assertEqual(calibration["preferences"]["example_sha256"], sha256(CUES))
        self.assertEqual(calibration["preferences"]["form_sha256"], sha256(FORMS))
        training = bundle["training"]
        self.assertEqual(training["study_sha256"], sha256(REPORTS / "calibration.json"))
        self.assertEqual(training["unit_sha256"], sha256(REPORTS / "units.json"))
        self.assertEqual(training["context_sha256"], sha256(CUES.parent / "lexical.tsv"))
        self.assertEqual(units["csv_sha256"], bundle["source_files"]["cedict.csv"])

    def test_dictionary_sources_and_test_results_are_for_the_same_release(self):
        archive = BASE / "qwen4.zip"
        evaluation = REPORTS / "evaluation.json"
        bundle = report(REPORTS / "bundle.json")
        digest = sha256(archive)
        self.assertEqual(bundle.pop("archive_sha256"), digest)
        self.assertEqual(report(evaluation)["inputs"]["archive_sha256"], digest)
        self.assertEqual(metadata(archive)[-1], report(evaluation)["binary_bytes"]["qwen4"])
        self.assertEqual(report(REPORTS / "benchmark.json")["evaluation_sha256"], sha256(evaluation))
        with zipfile.ZipFile(archive) as z:
            self.assertCountEqual(z.namelist(), [*SOURCES, "LICENSE", "NOTICE.txt", "manifest.json"])
            self.assertEqual(json.loads(z.read("manifest.json"), object_pairs_hook=unique_fields), bundle)
            self.assertEqual(z.read("LICENSE"), (ROOT / "LICENSE").read_bytes())
            self.assertEqual(z.read("NOTICE.txt").decode("utf-8"), NOTICE + ATTRIBUTION + CPP_NOTICE)
            for name in SOURCES:
                h = hashlib.sha256()
                with z.open(name) as f:
                    while chunk := f.read(1 << 20):
                        h.update(chunk)
                self.assertEqual(h.hexdigest(), bundle["source_files"][name], name)

    @unittest.skipUnless(shutil.which("mecab") and shutil.which("mecab-dict-index"), "needs MeCab")
    def test_decode_published_sources_without_any_training_corpus(self):
        sentences = [
            "我 在 北京 大學 學習 中文 。", "研究 生命 的 起源 。", "守株待兔",
            "你 喜欢 哪 种 花 ？", "我 喜歡 種花 。", "我 要 这个 。", "这 个 城市 的 总 人口 很 多",
            "我 只 要 一 碗 面 。", "只要 你 同意 就 行 。", "我 看 到 了 畫 中 的 山 。",
            "我 從 化州 來 。", "我 到 了 三亞 。", "到 了 九江 以後 。",
            "她 在 紐約 州 工作 。", "紐約 州立 大學", "這 是 性命攸關 的 事 。",
            "水 不可或缺 。", "我 得 了 九十 分 。", "他 十分 滿意 。",
            "這 道 題 有 十 分 。", "我 等 了 十 分钟 。", "他 剛 到 這裡 有點 水土不服 。",
            "天上 烏雲密布 。", "大家 决定 抱团取暖 。", "我 試駕 了 兩 款 新 車 。",
            "我们 在 研究 锕系元素 。", "他们 不会 就此 甘休 。", "警方 跨省 追凶 。",
        ]
        marks = "。！？!?"
        sentences.extend(f"这 道 题 有 十 分 {p}" for p in marks)
        for n in "二三四五六七八九":
            sentences.extend([f"他 得 了 {n}十 分 。", f"我 等 了 {n}十 分鐘 。"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "qwen"
            path.mkdir()
            manifest = unpack(BASE / "qwen4.zip", path)
            compile_dictionary(path.parent, path.name)
            verify_runtime(path, manifest["csv"]["rows"])
            expected = [s.split() for s in sentences]
            self.assertEqual(analyze(path, expected), expected)
            for mark, analysis in zip(marks, blocks(path, [(p,) for p in marks]), strict=True):
                [(a, b, fields)] = nodes(mark, analysis)
                self.assertEqual((a, b, fields.split(",")[0]), (0, 1, "PUNCT"))
            # State suffix examples once caused 广州 to split before 工作 and 读书.
            source = Source.bundled()
            cities = sorted({word[:-1] for t, s, pin, _ in source.rows.values()
                             if len(t) == 3 and t.endswith("州市")
                             and (t[:-1], s[:-1], pin.rsplit(" ", 1)[0]) in source.ids
                             for word in (t, s)})
            self.assertIn("蘇州", cities)
            self.assertIn("苏州", cities)
            for end in ["工作", "读书", "讀書"]:
                probes = [["他", "在", city, end] for city in cities]
                self.assertEqual(analyze(path, probes), probes)
            texts = ["飲食觀", "你喜欢哪种花？", "我喜歡種花。", "我吃了一碗面。",
                     "她写了三行字。", "今天去也行。"]
            targets = [("觀", "guan1", "觀"), ("种", "zhong3", "種"),
                       ("種花", "zhong4 hua1", "種花"), ("面", "mian4", "麵"),
                       ("行", "hang2", "行"), ("行", "xing2", "行")]
            for text, target, analysis in zip(texts, targets, blocks(path, [(s,) for s in texts]), strict=True):
                tokens = [(text[a:b], *fields.split(",", 6)[4:6]) for a, b, fields in nodes(text, analysis)]
                self.assertIn(target, tokens)

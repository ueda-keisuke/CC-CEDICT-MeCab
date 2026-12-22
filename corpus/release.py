"""Build versioned GitHub release assets offline from the evaluated dictionary."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from pos.annotation import INVENTORY
from pos.expand import export, observations, scoped_answers, summarize
from pos.pilot import unique_fields
from pos.source import Source
from .assess import unpack
from .bundle import ATTRIBUTION, BINARIES, CPP_NOTICE, ROOT, SOURCES
from .prepare import sha256
from .train import compile_dictionary

RESULTS = ROOT / "pos/results"
REPORTS = ROOT / "corpus/results"
REPO = "https://github.com/ueda-keisuke/CC-CEDICT-MeCab"
PROJECT = "cc-cedict-mecab"
USAGE = {
    "utf8": """已編譯詞典 · 已编译词典 · コンパイル済み辞書 · Compiled dictionary
MeCab 0.996, UTF-8, little-endian, dictionary format 102.
Keep dicrc, sys.dic, unk.dic, char.bin and matrix.bin together.
Run in this directory with MeCab installed.

    echo '我在北京大學學習中文。' | mecab -r /dev/null -d . -Owakati
    echo '我吃了一碗面。' | mecab -r /dev/null -d . -Otraditional
    echo '飲食觀' | mecab -r /dev/null -d .
""",
    "source": """詞典原始檔 · 词典源文件 · 辞書ソース · Dictionary sources
Run in this directory with MeCab 0.996 and mecab-dict-index installed.

    mecab-dict-index -d . -o . -f utf-8 -t utf-8
    echo '我在北京大學學習中文。' | mecab -r /dev/null -d . -Owakati

The source files already contain the learned costs. No training is necessary.
Use a separate directory for each version.
""",
    "annotations": """研究用自動標註 · 研究用自动标注 · 研究用の自動注釈 · Experimental annotations
自動產生的例句和語義關係可能有誤。 / 自动生成的例句和语义关系可能有误。
生成された語釈や用例、類義語には誤りが残ります。

entries.jsonl contains one UTF-8 JSON object per source entry.
entry preserves both spellings, the reading and the numbered English glosses.
pos.analyses and reference_pos are candidates. See inventory.json for definitions.
generated[].part refers to the original gloss number. The detail fields are
model suggestions and may contain factual or linguistic errors. See usage_notes
for editorial annotations. Empty fields do not rule out a usage.
Do not treat pending_fields, pending_relations or pending_uses as accepted values.
review.jsonl lists checks for review. Join by id. A flag does not imply an error.
report.json summarizes coverage, checks and counts of displayed and withheld fields.
""",
}


def version():
    number = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", number):
        raise ValueError("VERSION must contain MAJOR.MINOR.PATCH")
    return number


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


def metadata(archive):
    """Require the exact source, answer, training and evaluation snapshots."""
    bundle = load(REPORTS / "bundle.json")
    evaluation = load(REPORTS / "evaluation.json")
    full = load(RESULTS / "full.json")
    receipt = load(RESULTS / "receipts.json")
    count = bundle["csv"]["originals"]
    if (not receipt["complete"] or full["unavailable"] or count != receipt["totals"]["verified"]
            or count != full["coverage"]["entries"] or count != receipt["source_entries"]):
        raise ValueError("Incomplete lexical coverage")
    if (evaluation["inputs"]["split"] != "test"
            or evaluation["inputs"]["archive_sha256"] != bundle["archive_sha256"]
            or bundle["archive_sha256"] != sha256(archive)):
        raise ValueError("Expected the evaluated dictionary archive")
    answers = sha256(RESULTS / "paired.jsonl.gz")
    if (any(r["answers_sha256"] != answers for r in (full, receipt, bundle))
            or full["evidence_sha256"] != sha256(RESULTS / "evidence.jsonl")):
        raise ValueError("Unexpected lexical data or corpus counts")
    with (ROOT / "cedict_ts.u8").open(encoding="utf-8") as f:
        for line in f:
            if line.startswith("#! date="):
                stamp = line.removeprefix("#! date=").strip()
                datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
                return bundle, full, stamp, evaluation["binary_bytes"]["qwen4"]
            if not line.startswith("#"):
                break
    raise ValueError("Missing CC-CEDICT release date")


def annotations(directory, reference):
    """Restore the public data from scratch. No local databases or logs enter an asset."""
    directory.mkdir()
    records = scoped_answers(RESULTS / "paired.jsonl.gz", Source.bundled(), "all")
    stats = summarize(records)
    for name in ("answers_sha256", "evidence_sha256"):
        stats[name] = reference[name]
    export(directory, records, observations(RESULTS / "evidence.jsonl"), stats)
    if any(reference[k] != v for k, v in stats.items()):
        raise ValueError("Restored annotations differ from the recorded coverage or review counts")
    return {name: directory / name for name in ("entries.jsonl", "review.jsonl", "report.json")}


def write_asset(out, kind, number, stamp, bundle, payload):
    """Use a single root directory and stable ZIP metadata, independent of build paths."""
    stem = f"{PROJECT}-{number}-{kind}"
    path = out / f"{stem}.zip"
    tag = f"v{number}"
    note = (f"CC-CEDICT-MeCab {number}\nCC-CEDICT {stamp}\n{REPO}/releases/tag/{tag}\n\n"
            + USAGE[kind] + "\n" + ATTRIBUTION.replace("/blob/master/", f"/blob/{tag}/") + CPP_NOTICE)
    files = {**payload, "VERSION": (number + "\n").encode("ascii"), "LICENSE": ROOT / "LICENSE",
             "UNICODE-LICENSE.txt": ROOT / "pos/UNICODE-LICENSE.txt", "NOTICE.txt": note.encode("utf-8")}
    digests = {k: sha256(v) if isinstance(v, Path) else hashlib.sha256(v).hexdigest()
               for k, v in files.items()}
    manifest = {**bundle, "version": number, "asset": kind, "cc_cedict_date": stamp,
                "tag_inventory": INVENTORY["version"], "files": digests,
                "license": "CC-BY-SA-4.0",
                "release_url": f"{REPO}/releases/tag/{tag}"}
    manifest["input_archive_sha256"] = manifest.pop("archive_sha256")
    if kind == "utf8":
        manifest.update(mecab="0.996", charset="utf-8", byte_order="little", dictionary_format=102)
    content = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    files["manifest.json"] = content.encode("utf-8")
    date = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").timetuple()[:6]
    with zipfile.ZipFile(path, "x") as archive:
        for name, item in sorted(files.items()):
            entry = zipfile.ZipInfo(f"{stem}/{name}", date_time=date)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            data = item.read_bytes() if isinstance(item, Path) else item
            archive.writestr(entry, data, zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(path) as archive:
        for name, item in files.items():
            data = item.read_bytes() if isinstance(item, Path) else item
            if archive.read(f"{stem}/{name}") != data:
                raise ValueError(f"Packaging failed for {name}")
    return path


def verify_runtime(directory, rows):
    command = ["mecab", "-r", os.devnull, "-d", str(directory)]
    # MeCab 0.996 can return 1 after successfully printing dictionary info.
    probe = subprocess.run([*command, "-D"], capture_output=True, encoding="utf-8")
    if probe.returncode not in (0, 1) or probe.stderr:
        raise ValueError(f"Cannot inspect the compiled dictionary: {probe.stderr}")
    for key, value in (("version", "102"), ("size", str(rows)), ("charset", "utf-8")):
        if not re.search(rf"^{key}:\s*{value}$", probe.stdout, re.MULTILINE | re.IGNORECASE):
            raise ValueError(f"Unexpected dictionary {key}")
    for mode, sentence, expected in (
        ("wakati", "我在北京大學學習中文。", "我 在 北京 大學 學習 中文 。"),
        ("traditional", "我吃了一碗面。", "我 吃 了 一 碗 麵 。"),
        ("simplified", "他們只好抱團取暖。", "他们 只好 抱团取暖 。"),
    ):
        actual = subprocess.check_output([*command, "-O" + mode], input=sentence + "\n", encoding="utf-8")
        if actual.strip() != expected:
            raise ValueError(f"Unexpected {mode} output for {sentence}")


def build(out):
    number = version()
    if out.exists():
        raise FileExistsError(out)
    if sys.byteorder != "little" or any(
            subprocess.check_output([tool, "--version"], encoding="utf-8").strip() != "mecab of 0.996"
            for tool in ("mecab", "mecab-dict-index")):
        raise ValueError("Build the public binaries on a little-endian host with MeCab 0.996")
    archive = RESULTS / "qwen4.zip"
    bundle, full, stamp, size = metadata(archive)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp)
        stage, dic = root / "assets", root / "dictionary"
        stage.mkdir()
        dic.mkdir()
        manifest = unpack(archive, dic)
        if {**manifest, "archive_sha256": bundle["archive_sha256"]} != bundle:
            raise ValueError("Trained dictionary does not match its report")
        compile_dictionary(root, dic.name)
        if sum((dic / name).stat().st_size for name in BINARIES) != size:
            raise ValueError("Compiled dictionary size differs from the evaluation")
        verify_runtime(dic, bundle["csv"]["rows"])
        assets = {
            "utf8": {name: dic / name for name in (*BINARIES, "dicrc")},
            "source": {name: dic / name for name in SOURCES},
            "annotations": {**annotations(root / "lexicon", full), "inventory.json": ROOT / "pos/inventory.json"},
        }
        checksums = []
        for kind, payload in assets.items():
            path = write_asset(stage, kind, number, stamp, bundle, payload)
            checksums.append(f"{sha256(path)}  {path.name}\n")
        (stage / "SHA256SUMS").write_text("".join(checksums), encoding="ascii")
        stage.rename(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"{PROJECT} {version()}")
    parser.add_argument("out", type=Path, help="new directory for the three ZIPs and SHA256SUMS")
    args = parser.parse_args()
    build(args.out)
    print((args.out / "SHA256SUMS").read_text(encoding="ascii"), end="")

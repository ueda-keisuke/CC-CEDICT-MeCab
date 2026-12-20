"""Build the MeCab CSV from the MDBG CC-CEDICT v1 export."""

import argparse
import csv
import gzip
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

URL = "https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz"
ENTRY = re.compile(r"(\S+) (\S+) \[([^\]]+)\] /(.+/)")


def convert(source, output):
    writer = csv.writer(output, lineterminator="\n")
    expected = None
    entries = rows = 0
    preferred = {}
    for number, line in enumerate(source, 1):
        line = line.rstrip("\r\n")
        if line.startswith("#! entries="):
            expected = int(line.split("=", 1)[1])
        if not line or line.startswith("#"):
            continue

        match = ENTRY.fullmatch(line)
        if not match:
            raise ValueError(f"Invalid CC-CEDICT entry at line {number}: {line!r}")
        traditional, simplified, pinyin, definition = match.groups()
        entries += 1
        # MeCab stores word costs as signed 16-bit integers.
        cost = max(-32768, int(-400 * len(traditional) ** 1.5))
        # Collapse identical spellings only within this source entry.
        for surface in dict.fromkeys((traditional, simplified)):
            # Preserve the old converter's last-entry preference for ties.
            if surface in preferred:
                previous = preferred[surface]
                previous[3] += 1
                writer.writerow(previous)
            preferred[surface] = [
                surface, 0, 0, cost, "*", "*", "*", "*",
                pinyin, traditional, simplified, definition,
            ]
            rows += 1

    if not entries or entries != expected:
        raise ValueError(f"Expected {expected} entries from header, parsed {entries}")
    writer.writerows(preferred.values())
    return entries, rows


def build(directory, update=False):
    source = directory / "cedict_ts.u8"
    target = directory / "cedict.csv"
    with TemporaryDirectory(dir=directory) as tmp:
        candidate = source
        if update:
            candidate = Path(tmp) / source.name
            with urlopen(URL, timeout=60) as response:
                candidate.write_bytes(gzip.decompress(response.read()))

        staged = Path(tmp) / target.name
        with candidate.open(encoding="utf-8") as src, staged.open(
            "w", encoding="utf-8", newline=""
        ) as dst:
            counts = convert(src, dst)

        if update:
            candidate.replace(source)
        staged.replace(target)
        return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true",
                        help="download the latest CC-CEDICT before converting")
    args = parser.parse_args()
    entries, rows = build(Path(__file__).resolve().parent, args.update)
    print(f"{entries} CC-CEDICT entries -> {rows} MeCab rows")

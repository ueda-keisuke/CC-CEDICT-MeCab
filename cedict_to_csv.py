"""Build the MeCab CSV from the MDBG CC-CEDICT v1 export."""

import argparse
import csv
import gzip
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from short_units import unit_plan, word_cost

URL = "https://www.mdbg.net/chinese/export/cedict/cedict_1_0_ts_utf-8_mdbg.txt.gz"
ENTRY = re.compile(r"(\S+) (\S+) \[([^\]]+)\] /(.+/)")


def read_entries(source):
    expected = None
    entries = []
    for number, line in enumerate(source, 1):
        line = line.rstrip("\r\n")
        if line.startswith("#! entries="):
            expected = int(line.split("=", 1)[1])
        if not line or line.startswith("#"):
            continue

        match = ENTRY.fullmatch(line)
        if not match:
            raise ValueError(f"Invalid CC-CEDICT entry at line {number}: {line!r}")
        entries.append(match.groups())
    if not entries or len(entries) != expected:
        raise ValueError(f"Expected {expected} entries from header, parsed {len(entries)}")
    return entries


def convert(source, output, *, short=True, overrides=None):
    writer = csv.writer(output, lineterminator="\n")
    entries = read_entries(source)
    selected, support = unit_plan(entries, overrides) if short else (None, {})
    rows = 0
    preferred = {}
    for traditional, simplified, pinyin, definition in entries:
        cost = word_cost((traditional, simplified, pinyin), definition, selected)
        # Collapse identical spellings only within this source entry.
        for surface in dict.fromkeys((traditional, simplified)):
            # Preserve the old converter's last-entry preference for ties.
            if surface in preferred:
                previous = preferred[surface]
                previous[3] += 1
                writer.writerow(previous)
            # Break equal-length path ties with dictionary evidence, not an
            # estimate of token frequency. Apply the same bonus to all readings.
            adjusted = max(-32768, cost - support.get(surface, 0).bit_length())
            preferred[surface] = [
                surface, 0, 0, adjusted, "*", "*", "*", "*",
                pinyin, traditional, simplified, definition,
            ]
            rows += 1

    writer.writerows(preferred.values())
    return len(entries), rows


def build(directory, update=False, *, short=True):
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
            counts = convert(src, dst, short=short)

        if update:
            candidate.replace(source)
        staged.replace(target)
        return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true",
                        help="download the latest CC-CEDICT before converting")
    parser.add_argument("--legacy-costs", action="store_true",
                        help="restore the previous length-only costs")
    args = parser.parse_args()
    entries, rows = build(Path(__file__).resolve().parent, args.update,
                          short=not args.legacy_costs)
    print(f"{entries} CC-CEDICT entries -> {rows} MeCab rows")

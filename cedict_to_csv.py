"""Build the MeCab CSV from the MDBG CC-CEDICT v1 export."""

import argparse
import csv
import gzip
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from short_units import reading_preferences, unit_plan, word_cost
from word_context import MODEL, contexts, read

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


def convert(source, output, *, short=True, overrides=None, source_order=False, observed=None,
            context_ids=None, default_context=0):
    writer = csv.writer(output, lineterminator="\n")
    entries = read_entries(source)
    selected, support = unit_plan(entries, overrides) if short else (None, {})
    winners = reading_preferences(entries, observed) if short and not source_order else {}
    context_ids = context_ids or {}
    rows = 0
    preferred = {}
    for traditional, simplified, pinyin, definition in entries:
        key = traditional, simplified, pinyin
        cost = word_cost(key, definition, selected)
        # Collapse identical spellings only within this source entry.
        for surface in dict.fromkeys((traditional, simplified)):
            # Use source order only when there is no clear reading preference.
            if surface in preferred:
                previous = preferred[surface]
                if surface not in winners:
                    previous[3] += 1
                writer.writerow(previous)
            # Break equal-length path ties with dictionary evidence, not an
            # estimate of token frequency. Apply the same bonus to all readings.
            adjusted = max(-32768, cost - support.get(surface, 0).bit_length())
            if surface in winners and winners[surface] != key:
                adjusted += 1
            context = context_ids.get(surface, default_context)
            preferred[surface] = [
                surface, context, context, adjusted, "*", "*", "*", "*",
                pinyin, traditional, simplified, definition,
            ]
            rows += 1

    writer.writerows(preferred.values())
    return len(entries), rows


def build(directory, update=False, *, short=True, source_order=False, model=MODEL):
    source = directory / "cedict_ts.u8"
    target = directory / "cedict.csv"
    with TemporaryDirectory(dir=directory) as tmp:
        candidate = source
        if update:
            candidate = Path(tmp) / source.name
            with urlopen(URL, timeout=60) as response:
                candidate.write_bytes(gzip.decompress(response.read()))

        ids, matrix = contexts(read(model) if short and not source_order and model else {})
        staged = Path(tmp) / target.name
        table = Path(tmp) / "matrix.def"
        table.write_text(matrix, encoding="utf-8")
        with candidate.open(encoding="utf-8") as src, staged.open(
            "w", encoding="utf-8", newline=""
        ) as dst:
            counts = convert(src, dst, short=short, source_order=source_order, context_ids=ids)

        if update:
            candidate.replace(source)
        staged.replace(target)
        table.replace(directory / "matrix.def")
        return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true",
                        help="download the latest CC-CEDICT before converting")
    parser.add_argument("--legacy-costs", action="store_true",
                        help="restore the previous length-only costs")
    parser.add_argument("--source-order", action="store_true",
                        help="disable reading preferences and favor the last entry on ties")
    correction = parser.add_mutually_exclusive_group()
    correction.add_argument("--model", type=Path, default=MODEL, help="learned word-pair TSV")
    correction.add_argument("--no-corrections", action="store_true",
                            help="use the short-unit dictionary before correction training")
    args = parser.parse_args()
    entries, rows = build(Path(__file__).resolve().parent, args.update,
                          short=not args.legacy_costs, source_order=args.source_order,
                          model=None if args.no_corrections else args.model)
    print(f"{entries} CC-CEDICT entries -> {rows} MeCab rows")

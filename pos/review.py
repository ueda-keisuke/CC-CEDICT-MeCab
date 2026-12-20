"""List unstable tag/form choices across complete --by-part runs as TSV."""

import argparse
import csv
import sys
from pathlib import Path

from .pilot import cases, labels, predictions


def disagreements(samples, runs):
    """Select review cases without consulting provisional labels or self-reports."""
    for key, case in samples.items():
        choices = [labels(run[key])["candidate"] for run in runs]
        shared = set.intersection(*choices)
        if all(s == shared for s in choices):
            continue
        cells = [" ".join(f"{tag}/{form}" for tag, form in sorted(s - shared)) or "-"
                 for s in choices]
        yield [key, case["source"], *cells]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+", help="two or more answer JSONL files")
    args = parser.parse_args()
    if len(args.paths) < 2:
        parser.error("provide at least two answer files")
    try:
        samples = cases()
        runs = [predictions(samples, path, True) for path in args.paths]
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(["id", "source", *args.paths])
        writer.writerows(disagreements(samples, runs))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

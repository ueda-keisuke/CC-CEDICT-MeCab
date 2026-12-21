"""Corroborate single-character CC-CEDICT variant links against Unihan 18.0.0."""

import argparse
import csv
import hashlib
import re
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

from .annotation import HERE
from .source import Source

SHA256 = "4c93ea9c1f636451729a840978f1667a53886af37ba854fdcce109721c63d43e"
FILE = HERE / "verified-variants.tsv"
HEADER = ["id", "target", "property"]
PROPERTIES = ("kSemanticVariant", "kZVariant")


def reciprocal(lines):
    """Exclude partial semantic overlap and lookalikes, even if both directions exist."""
    observations = {prop: set() for prop in PROPERTIES}
    for line in lines:
        if not line.startswith("U+"):
            continue
        point, prop, references = line.rstrip("\r\n").split("\t")
        if prop not in observations:
            continue
        a = chr(int(point[2:], 16))
        for token in references.split():
            b = chr(int(token.split("<", 1)[0][2:], 16))
            if a != b:
                observations[prop].add((a, b))
    mutual = {}
    for prop in PROPERTIES:
        for a, b in observations[prop]:
            if (b, a) in observations[prop]:
                mutual.setdefault((a, b), prop)
    return mutual


def matches(source, evidence):
    for key, (t, s, pin, gloss) in source.rows.items():
        if not (len(t) == len(s) == 1 and "/" not in gloss.rstrip("/")
                and gloss.startswith(("variant of ", "old variant of "))):
            continue
        link = source.redirects(key).get("1")
        if not link or link["state"] != "linked" or len(link["path"]) != 1:
            continue
        target, = link["path"]
        tt, ss, pp, _ = source.rows[target]
        # The shared-spelling rule already handles matching simplified forms.
        if (len(tt) == len(ss) == 1 and s != ss and pin == pp and (t, tt) in evidence):
            yield key, target, evidence[t, tt]


def extract(archive, output):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Expected the published Unicode 18.0.0 Unihan.zip")
    with ZipFile(archive) as z:
        evidence = reciprocal(z.read("Unihan_Variants.txt").decode("utf-8").splitlines())
    rows = sorted(matches(Source.bundled(), evidence))
    with output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(rows)
    return len(rows)


@lru_cache(maxsize=1)
def verified():
    result = {}
    with FILE.open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f, delimiter="\t")
        if next(rows, None) != HEADER:
            raise ValueError("Invalid variant check header")
        for key, target, prop in rows:
            if (not all(re.fullmatch("[0-9a-f]{24}", k) for k in (key, target)) or key == target
                    or key in result or prop not in PROPERTIES):
                raise ValueError("Invalid or duplicate variant check")
            result[key] = (target, prop)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    print(extract(args.archive, args.out))

"""Share MeCab contexts only when every reachable connection cost is identical."""

from array import array
import csv
import struct

from .train import compile_dictionary

TABLES = ("cedict.csv", "unk.def")


def read_matrix(path, *, sparse=False):
    """Keep signed costs in arrays even for dictionaries with millions of edges."""
    with path.open(encoding="utf-8") as f:
        nr, nl = map(int, next(f).split())
        if not (0 < nr <= 65535 and 0 < nl <= 65535 and nr * nl < 2**31):
            raise ValueError("Invalid matrix dimensions")
        table = [array("h", [0]) * nl for _ in range(nr)]
        seen = bytearray(nr * nl)
        for line in f:
            r, l, value = map(int, line.split())
            if not (0 <= r < nr and 0 <= l < nl and -32768 <= value <= 32767):
                raise ValueError("Invalid matrix cell")
            i = r * nl + l
            if seen[i]:
                raise ValueError("Duplicate matrix cell")
            seen[i] = 1
            table[r][l] = value
    if not sparse and 0 in seen:
        raise ValueError("Incomplete original matrix")
    return table


def reachable(directory, nr, nl):
    # ID 0 belongs to BOS/EOS even when no word uses it.
    right, left = {0}, {0}
    for name in TABLES:
        with (directory / name).open(encoding="utf-8", newline="") as f:
            for row in csv.reader(f):
                left.add(int(row[1]))
                right.add(int(row[2]))
    if min(right) < 0 or max(right) >= nr or min(left) < 0 or max(left) >= nl:
        raise ValueError("Context ID outside the matrix")
    return sorted(right), sorted(left)


def identities(ids, signatures):
    """Deduplicate by full vectors, keeping BOS/EOS separate even on an exact tie."""
    mapping, index, keep = {}, {}, []
    for i, vector in zip(ids, signatures, strict=True):
        if i == 0 or vector not in index:
            if i != 0:
                index[vector] = len(keep)
            keep.append(i)
        mapping[i] = 0 if i == 0 else index[vector]
    return mapping, keep


def remap(path, right, left):
    replacement = path.with_suffix(".tmp")
    with path.open(encoding="utf-8", newline="") as f, replacement.open("x", encoding="utf-8", newline="") as g:
        out = csv.writer(g, lineterminator="\n")
        for row in csv.reader(f):
            row[1:3] = left[int(row[1])], right[int(row[2])]
            out.writerow(row)
    replacement.replace(path)


def compact(directory, nr, nl, cost):
    """Write unique rows/columns, then check the compiled table on every original pair."""
    right, left = reachable(directory, nr, nl)
    rows = {r: array("h", (cost(r, l) for l in left)) for r in right}
    rmap, distinct_r = identities(right, (row.tobytes() for row in rows.values()))
    columns = (array("h", (rows[r][j] for r in distinct_r)).tobytes() for j in range(len(left)))
    lmap, distinct_l = identities(left, columns)
    for name in TABLES:
        remap(directory / name, rmap, lmap)

    dims = len(distinct_r), len(distinct_l)
    positions = {l: j for j, l in enumerate(left)}
    with (directory / "matrix.def").open("x", encoding="utf-8") as f:
        print(*dims, file=f)
        for i, r in enumerate(distinct_r):
            for j, l in enumerate(distinct_l):
                value = rows[r][positions[l]]
                # MeCab 0.996 initializes all cells to zero before reading matrix.def.
                if value or (i, j) == (0, 0):
                    print(i, j, value, file=f)
    compile_dictionary(directory.parent, directory.name)
    with (directory / "matrix.bin").open("rb") as f:
        if struct.unpack("HH", f.read(4)) != dims:
            raise ValueError("Unexpected compiled dimensions")
        cells = array("h", f.read())
    if len(cells) != dims[0] * dims[1]:
        raise ValueError("Unexpected compiled matrix size")
    offsets = [lmap[l] * dims[0] for l in left]
    for r, row in rows.items():
        i = rmap[r]
        if any(value != cells[offset + i] for value, offset in zip(row, offsets, strict=True)):
            raise ValueError(f"Compaction changed costs at right ID {r}")
    return {"uncompressed": [nr, nl], "reachable": [len(right), len(left)], "matrix": list(dims),
            "verified_transitions": len(right) * len(left)}

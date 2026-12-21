"""Benchmark the MeCab CLI on exactly the UD sentences retained for assessment."""

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .assess import NAMES, dictionaries, sample, text_of
from .prepare import sha256


def measure(args, source, sink):
    """Time one new MeCab process. Use the RSS of this process, excluding Python."""
    source.seek(0)
    actions = [(os.POSIX_SPAWN_DUP2, source.fileno(), 0), (os.POSIX_SPAWN_DUP2, sink.fileno(), 1)]
    start = time.perf_counter_ns()
    pid = os.posix_spawn(args[0], args, os.environ, file_actions=actions)
    _, status, info = os.wait4(pid, 0)
    duration = time.perf_counter_ns() - start
    code = os.waitstatus_to_exitcode(status)
    if code:
        raise subprocess.CalledProcessError(code, args)
    return {"elapsed_ns": duration, "peak_rss_bytes": info.ru_maxrss * (1 if sys.platform == "darwin" else 1024)}


def workload(rows, minimum):
    if minimum < 1:
        raise ValueError("Expected a positive number of sentences")
    lines = [text_of(tokens) for part in rows.values() for tokens in part]
    if not lines or any(not line or any(c.isspace() for c in line) for line in lines):
        raise ValueError("Expected nonempty UD sentences without whitespace")
    copies = (minimum + len(lines) - 1) // len(lines)
    stats = {"views": {k: len(v) for k, v in rows.items()}, "repetitions": copies,
             "sentences": len(lines) * copies, "characters": sum(map(len, lines)) * copies}
    return lines, ("\n".join(lines) + "\n").encode("utf-8"), stats


def run(paths, lines, block, stats, trials):
    if trials < 1:
        raise ValueError("Expected a positive number of trials")
    program = shutil.which("mecab")
    if not program or sys.platform not in ("darwin", "linux"):
        raise ValueError("Requires MeCab on macOS or Linux")
    commands = {k: [program, "-r", os.devnull, "-d", str(d), "-Owakati"] for k, d in paths.items()}
    data = {k: [] for k in NAMES}
    with tempfile.TemporaryFile() as source, open(os.devnull, "wb") as sink:
        for _ in range(stats["repetitions"]):
            source.write(block)
        source.flush()
        for args in commands.values():
            out = subprocess.run(args, input=block, capture_output=True, check=True).stdout
            if [s.replace(" ", "") for s in out.decode("utf-8").splitlines()] != lines:
                raise ValueError("MeCab did not return every input surface")
        for i in range(trials):
            for k in NAMES[i % len(NAMES):] + NAMES[:i % len(NAMES)]:
                data[k].append(measure(commands[k], source, sink))
    results = {}
    for k, runs in data.items():
        elapsed = statistics.median(r["elapsed_ns"] for r in runs)
        results[k] = {"trials": runs, "median_chars_per_second": round(stats["characters"] * 1e9 / elapsed),
                      "median_peak_rss_bytes": statistics.median(r["peak_rss_bytes"] for r in runs)}
    return {"system": platform.system(), "os_release": platform.release(), "machine": platform.machine(),
            "mecab": subprocess.check_output([program, "--version"], encoding="utf-8").strip(),
            "mecab_sha256": sha256(Path(program)), "workload": stats, "results": results}


def benchmark(directory, archive, report, minimum=50000, trials=6):
    reference = json.loads(report.read_text(encoding="utf-8"))
    rows, _, _ = sample(directory, archive, reference["inputs"]["split"], replay=report)
    lines, block, stats = workload(rows, minimum)
    with tempfile.TemporaryDirectory() as temp:
        paths, _ = dictionaries(Path(temp), archive)
        result = run(paths, lines, block, stats, trials)
    return {"evaluation_sha256": sha256(report), **result}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("archive", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--minimum", type=int, default=50000)
    p.add_argument("--trials", type=int, default=6)
    args = p.parse_args()
    result = benchmark(args.directory, args.archive, args.report, args.minimum, args.trials)
    with args.out.open("x", encoding="utf-8") as f:
        print(json.dumps(result, indent=2, ensure_ascii=False), file=f)
    for name, data in result["results"].items():
        print(name, data["median_chars_per_second"], "characters/s,", data["median_peak_rss_bytes"], "bytes RSS")

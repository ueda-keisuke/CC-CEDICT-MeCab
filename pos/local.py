"""Run the pilot against llama-server over a local Unix socket, one entry per call."""

import argparse
import http.client
import json
import socket
from collections import Counter
from pathlib import Path

from . import by_part
from .annotation import parse_entry, schema, system_prompt, validate
from .pilot import cases, compare, contrast_coverage, unique_fields


class LocalConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=300)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.path))


def ask(path, system, entry, contract):
    payload = {
        "model": "local",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(entry, ensure_ascii=False, separators=(",", ":"))},
        ],
        "temperature": 0, "seed": 17, "max_tokens": 1024, "cache_prompt": True,
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "annotation", "strict": True, "schema": contract,
        }},
    }
    conn = LocalConnection(path)
    try:
        conn.request("POST", "/v1/chat/completions", json.dumps(payload).encode(),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"llama-server returned HTTP {response.status}: {response.reason}")
        data = json.loads(response.read())
    finally:
        conn.close()
    choice = data["choices"][0]
    return choice["message"]["content"], choice["finish_reason"], data["usage"]


def run(samples, path, output, keyed):
    output.mkdir(parents=True, exist_ok=False)
    system = system_prompt("by_part.md" if keyed else "prompt.md")
    (output / "system.txt").write_text(system, encoding="utf-8")
    answers, errors = {}, {}
    rule_only = set()
    usage = Counter()
    with (output / "answers.jsonl").open("w", encoding="utf-8") as out:
        for n, (key, case) in enumerate(samples.items(), 1):
            entry = parse_entry(case["source"])
            plan = by_part.request(entry) if keyed else (entry, schema())
            if plan is None:
                answers[key] = by_part.normalize(entry)
                usage["rule_only"] += 1
                rule_only.add(key)
                continue

            raw, finish, tokens = ask(path, system, *plan)
            usage["calls"] += 1
            for name in ("prompt_tokens", "completion_tokens"):
                usage[name] += tokens[name]
            try:
                if finish != "stop":
                    raise ValueError(f"Incomplete generation: {finish}")
                response = json.loads(raw, object_pairs_hook=unique_fields)
                if keyed:
                    answers[key] = by_part.normalize(entry, response)
                else:
                    validate(entry, response)
                    answers[key] = response
                print(json.dumps({"id": key, "answer": response}, ensure_ascii=False),
                      file=out, flush=True)
            except ValueError as exc:
                errors[key] = str(exc)
            print(f"{n}/{len(samples)} {key} {errors.get(key, 'ok')}", flush=True)

    # Keep invalid responses visible. Only compute micro scores on validated records.
    valid = {k: samples[k] for k in answers}
    sent_valid = {k: case for k, case in valid.items() if k not in rule_only}
    result = {
        "total": len(samples), "valid": len(valid), "errors": errors, "usage": usage,
        "scores_on_valid_calls": compare(sent_valid, answers)["scores"],
        "comparison_of_valid": compare(valid, answers),
    }
    return result, answers


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket", type=Path, help="path to the llama-server .sock")
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--by-part", action="store_true", help="constrain output per gloss")
    args = parser.parse_args()
    samples = cases()
    report, answers = run(samples, args.socket, args.output, args.by_part)
    report["contrasts"] = contrast_coverage(samples, answers)
    (args.output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{report['valid']}/{report['total']} valid")
    if report["errors"]:
        raise SystemExit(1)

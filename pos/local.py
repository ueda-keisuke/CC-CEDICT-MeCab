"""Run the pilot against llama-server over a local Unix socket."""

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
    def __init__(self, path, *, timeout=300):
        super().__init__("localhost", timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.path))


def ask(path, system, entry, contract, *, max_tokens=1024):
    payload = {
        "model": "local",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(entry, ensure_ascii=False, separators=(",", ":"))},
        ],
        "temperature": 0, "seed": 17, "max_tokens": max_tokens, "cache_prompt": True,
    }
    if isinstance(contract, str):
        payload["grammar"] = contract
    else:
        payload["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "annotation", "strict": True, "schema": contract,
        }}
    # A multi-sense entry may generate thousands of tokens. With many independent
    # requests in flight, allow for a per-slot decode rate down to 2 tokens/s.
    conn = LocalConnection(path, timeout=max(300, max_tokens // 2))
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


GROUP_GUIDE = """The input contains independent records under letter keys A through E
(or a subset). Apply the following instructions independently to EACH record.
Return one object with the same letter keys, each holding its complete answer.
Do not borrow senses, readings, part numbers or candidates between records.

"""


def groups(pending, order):
    if not order:
        for key, plan in pending.items():
            yield [key], plan
        return

    # Use stable IDs to avoid grouping by difficulty, reading or part of speech.
    keys = sorted(pending)
    for start in range(0, len(keys), 5):
        batch = keys[start:start + 5]
        if order == "reverse":
            batch.reverse()
        inputs, fields = {}, {}
        for name, key in zip("ABCDE", batch):
            inputs[name], fields[name] = pending[key]
        yield batch, (inputs, {
            "type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False,
        })


def unpack(raw, finish, group_size, grouped):
    if finish != "stop":
        raise ValueError(f"Incomplete generation: {finish}")
    response = json.loads(raw, object_pairs_hook=unique_fields)
    if not grouped:
        return [response]
    names = "ABCDE"[:group_size]
    if not isinstance(response, dict) or set(response) != set(names):
        raise ValueError("Response must have exactly the requested letter keys")
    return [response[name] for name in names]


def run(samples, path, output, keyed, order=None):
    if order and (not keyed or order not in ("forward", "reverse")):
        raise ValueError("The grouping experiment requires --by-part and a valid order")
    output.mkdir(parents=True, exist_ok=False)
    system = system_prompt("by_part.md" if keyed else "prompt.md")
    if order:
        system = GROUP_GUIDE + system
    (output / "system.txt").write_text(system, encoding="utf-8")
    answers, errors = {}, {}
    rule_only = set()
    usage = Counter()
    pending = {}
    for key, case in samples.items():
        entry = parse_entry(case["source"])
        plan = by_part.request(entry) if keyed else (entry, schema())
        if plan is None:
            answers[key] = by_part.normalize(entry)
            usage["rule_only"] += 1
            rule_only.add(key)
        else:
            pending[key] = plan
    with (output / "answers.jsonl").open("w", encoding="utf-8") as out:
        for keys, plan in groups(pending, order):
            raw, finish, tokens = ask(path, system, *plan)
            usage["calls"] += 1
            for name in ("prompt_tokens", "completion_tokens"):
                usage[name] += tokens[name]
            try:
                responses = unpack(raw, finish, len(keys), order)
            except ValueError as exc:
                errors.update(dict.fromkeys(keys, str(exc)))
                continue
            for key, response in zip(keys, responses):
                entry = parse_entry(samples[key]["source"])
                try:
                    if keyed:
                        answers[key] = by_part.normalize(entry, response)
                    else:
                        validate(entry, response)
                        answers[key] = response
                    print(json.dumps({"id": key, "answer": response}, ensure_ascii=False),
                          file=out, flush=True)
                except ValueError as exc:
                    errors[key] = str(exc)
                n = len(answers) + len(errors)
                print(f"{n}/{len(samples)} {key} {errors.get(key, 'ok')}", flush=True)

    # Keep invalid responses visible. Only compute micro scores on validated records.
    valid = {k: samples[k] for k in answers}
    sent_valid = {k: case for k, case in valid.items() if k not in rule_only}
    result = {
        "total": len(samples), "valid": len(valid), "errors": errors, "usage": usage,
        "groups_of_five": order,
        "scores_on_valid_calls": compare(sent_valid, answers)["scores"],
        "comparison_of_valid": compare(valid, answers),
    }
    return result, answers


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("socket", type=Path, help="path to the llama-server .sock")
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--by-part", action="store_true", help="constrain output per gloss")
    parser.add_argument("--groups-of-five", choices=("forward", "reverse"),
                        help="compare five records per prompt, ordered by ID within each group")
    args = parser.parse_args()
    if args.groups_of_five and not args.by_part:
        parser.error("--groups-of-five requires --by-part")
    samples = cases()
    report, answers = run(samples, args.socket, args.output, args.by_part, args.groups_of_five)
    report["contrasts"] = contrast_coverage(samples, answers)
    (args.output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{report['valid']}/{report['total']} valid")
    if report["errors"]:
        raise SystemExit(1)

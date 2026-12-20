"""Review signals from independent sources, computed without another model pass."""

import re
from collections import Counter


def checks(record, evidence):
    flags = []
    pos = record["pos"]
    tags = {a["tag"] for a in pos["analyses"]}
    upos = {tag.split(".")[0] for tag in tags}
    forms = {a["tag"] + ":" + a["form"] for a in pos["analyses"]}
    if pos["unresolved"]:
        flags.append({"kind": "unresolved", "parts": pos["unresolved"]})
    for number, decision in record.get("editorial", {}).items():
        if not decision["consistent"]:
            flags.append({"kind": "editorial_conflict", "part": int(number), "value": decision["kind"]})
    for tag, count in evidence.get("gsd_upos", {}).items():
        if count >= 2 and tag not in upos:
            flags.append({"kind": "gsd_pos", "value": tag, "n": count})
    for label, count in evidence.get("teacher", {}).items():
        if count >= 2 and label not in forms:
            flags.append({"kind": "teacher_pos", "value": label, "n": count})
    seg = record.get("segmentation")
    if seg and (seg["cuts"] != seg["rule_cuts"] or seg["blocked"]):
        flags.append({"kind": "short_units"})

    generated = record["generated"]
    frames = {f for item in generated for f in item["detail"]["frames"]}
    # An observed UD complement is evidence for a possible use, never an
    # assignment of the meaning, control relation or valency of every sense.
    signals = Counter()
    for label, count in evidence.get("gsd_complements", {}).items():
        deps = set(label.split("+"))
        if "ccomp" in deps:
            signals["CLAUSE"] += count
        if "xcomp" in deps:
            signals["VP"] += count
        if "obj" in deps and "iobj" in deps:
            signals["DOUBLE"] += count
        elif "obj" in deps and "xcomp" not in deps:
            signals["NP"] += count
    if {"SUBJECT_VP", "OBJECT_VP"} & frames:
        frames.add("VP")
    for label, n in signals.items():
        if n >= 2 and label not in frames:
            flags.append({"kind": "gsd_complement", "value": label, "n": n})
    classifiers = {item["detail"]["classifier"] for item in generated}
    for info in record["explicit"].values():
        for link in info.get("links", []):
            if link["relation"] == "classifier":
                classifiers.update(link["key"][:2])
    for label, count in evidence.get("gsd_classifiers", {}).items():
        if count >= 2 and label not in classifiers:
            flags.append({"kind": "gsd_classifier", "value": label, "n": count})
    for item in generated:
        detail = item["detail"]
        n = item["part"]
        explicit = record["explicit"].get(str(n), {})
        for label in explicit.get("labels", []):
            if label["kind"] == "region" and label["value"] in ("Tw", "HK", "PRC"):
                expected = {"Tw": "TW", "HK": "HK", "PRC": "CN"}[label["value"]]
                if expected not in detail["usage"]:
                    flags.append({"kind": "source_region", "part": n, "value": expected})
        if item["form"] == "SEP" and set(detail["frames"]) & {"SUBJECT_VP", "CLAUSE", "DOUBLE"}:
            flags.append({"kind": "separable_frame", "part": n})
        entry = record["entry"]
        # Flag possible leaked column names such as "~recipe" or "colloc2~".
        # A Latin term can also be legitimate. Do not erase it automatically.
        collocation = detail["collocation"].replace(entry["simplified"], "~", 1)
        if (re.fullmatch(r"(?:[A-Za-z0-9]+~|~[A-Za-z0-9]+)", collocation)
                and re.search(r"[A-Za-z]", collocation)):
            flags.append({"kind": "latin_collocation", "part": n})
        if detail["antonym"] in ("个", "种", "匹", "场", "条", "枚", "瓶", "度"):
            flags.append({"kind": "possible_classifier_in_antonym", "part": n})
        if detail["zh"] in (entry["traditional"], entry["simplified"], "~"):
            flags.append({"kind": "circular_paraphrase", "part": n})
        if item["issues"]:
            flags.extend({"kind": issue, "part": n} for issue in item["issues"])
    for issue in record.get("alignment_issues", []):
        flags.append({"kind": issue["issue"], "part": issue["part"]})
    return flags

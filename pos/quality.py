"""Separate suspect generated text from usable fields, without modifying source data."""

import csv
import re
from collections import Counter
from functools import lru_cache

from .annotation import HERE, features, validate
from .enrich import DOMAIN, FRAMES, SEMANTIC, STRINGS, USAGE

FORMAT = re.compile(r"[{}\[\]<>\\|\x60]|'{2}|%[sd]|[,，]{2}|(?:let me|tool_call|未知字段)"
                    r"|(?:NOUN|VERB|PROPN|GENERAL|UNKNOWN|ADJ\.|ADV\.|MAIN|colloc|synonym|classifier)")
PAIRS = ("（）", "「」", "『』", "《》", "“”", "()")
LABELS = frozenset(DOMAIN + FRAMES + SEMANTIC + USAGE)
HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
LOOP = re.compile(r"([\u3400-\u9fff、，]{3,})\1{2,}|([\u3400-\u9fff])\2{4,}|([\u3400-\u9fff]{2})\3{3,}")
INCOMPLETE = re.compile(r"[,，、；（《“「]$|(?:相当于|本字为|意思是|又称为|也称为|参见条目|常用来|"
                        r"常与|多与|也与|通常与|[,，、；]与|[,，、；]表示|[,，、；]指|[,，、；]即)$"
                        r"|^(?:见|本字|见词条|参见.*词条|另见|与|用于|用在|同前|亦作|表示|指|同|一种)$"
                        r"|(?:意为|又称|全称为|特指|汉字写作|符号写作|[今现也]写作|[前后中]表示)$"
                        r"|(?:^|[，；、])(?:古同|同|[仅只多]?用于|写作|被称为)$"
                        r"|(?:^|[，；、])(?:见于|同上|参见|一般用于|多用于|仅见于|常用于|多见于|同义词为)$")


@lru_cache(maxsize=1)
def reviewed():
    """An exclusion is specific to a source ID, gloss, label and exact generated value."""
    result = {}
    with (HERE / "reviewed.tsv").open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f, delimiter="\t")
        if next(rows, None) != ["id", "part", "tag", "form", "field", "value", "reason"]:
            raise ValueError("Invalid reviewed field header")
        for key, n, tag, form, field, value, reason in rows:
            features(tag, form)
            index = (int(n), tag, form, field, value)
            if (not re.fullmatch("[0-9a-f]{24}", key) or int(n) <= 0 or not value or not reason
                    or field not in (*STRINGS, "analysis") or index in result.setdefault(key, {})):
                raise ValueError(f"Invalid or duplicate reviewed field for {key}/{n}")
            result[key][index] = reason
    return result


def curate(record):
    """Withhold reviewed proposals without dropping a POS supported by another part."""
    record = editorial_pos(record)
    decisions = reviewed().get(record["id"])
    if not decisions:
        return record
    uses, pending, removed, kept = [], [], set(), set()
    for item in record["generated"]:
        key = (item["part"], item["tag"], item["form"])
        if reason := decisions.get((*key, "analysis", item["detail"]["zh"])):
            pending.append({**item, "reason": reason})
            removed.add(key)
        else:
            kept.add(key)
            uses.append(item)
    if not pending:
        return record
    pos = record["pos"]
    analyses = []
    for item in pos["analyses"]:
        parts = [n for n in item["parts"] if (n, item["tag"], item["form"]) not in removed - kept]
        if parts:
            analyses.append({**item, "parts": parts})
    missing = {n for n, *_ in removed} - {n for item in analyses for n in item["parts"]}
    pos = {**pos, "analyses": analyses, "unresolved": sorted(set(pos["unresolved"]) | missing),
           "review": sorted(set(pos["review"]) | {"UNCERTAIN"})}
    validate(record["entry"], pos)
    return {**record, "pos": pos, "generated": uses, "pending_uses": pending}


@lru_cache(maxsize=1)
def usage_notes():
    notes = {}
    with (HERE / "usage-notes.tsv").open(encoding="utf-8", newline="") as f:
        rows = csv.DictReader(f, delimiter="\t")
        if rows.fieldnames != ["id", "part", "traditional", "simplified", "pinyin", "note", "source", "tag", "form"]:
            raise ValueError("Invalid usage note header")
        for note in rows:
            key, n = note["id"], note["part"]
            if (not re.fullmatch("[0-9a-f]{24}", key) or not re.fullmatch("[1-9][0-9]*", n)
                    or not note["note"] or not note["source"].startswith("https://")
                    or n in notes.setdefault(key, {})):
                raise ValueError(f"Invalid or duplicate usage note for {key}/{n}")
            if (note["tag"], note["form"]) != ("-", "-"):
                features(note["tag"], note["form"])
            notes[key][n] = note
    return notes


def notes_for(row):
    notes = usage_notes().get(row["id"], {})
    for n, note in notes.items():
        if (n not in row["entry"]["parts"] or any(
                note[k] != row["entry"][k] for k in ("traditional", "simplified", "pinyin"))):
            raise ValueError("Usage note no longer matches its entry")
    return notes


def editorial_pos(row):
    """Replace only sourced parts; retain the original judgment and any review flags."""
    edits = {int(n): (v["tag"], v["form"]) for n, v in notes_for(row).items() if v["tag"] != "-"}
    if not edits:
        return row
    original = row["pos"]
    grouped = {}
    for item in original["analyses"]:
        parts = set(item["parts"]) - edits.keys()
        if parts:
            grouped[item["tag"], item["form"]] = parts
    for n, key in edits.items():
        grouped.setdefault(key, set()).add(n)
    analyses = [{"tag": tag, "form": form, "parts": sorted(parts)} for (tag, form), parts in grouped.items()]
    pos = {**original, "analyses": analyses, "unresolved": sorted(set(original["unresolved"]) - edits.keys())}
    validate(row["entry"], pos)
    return {**row, "pos": pos, "model_pos": original}


def project_units(entry, seg):
    """Apply the same validated cut positions to both source spellings."""
    offsets = [0, *seg["cuts"], len(entry["traditional"])]
    forms = {k: " ".join(entry[k][a:b] for a, b in zip(offsets, offsets[1:]))
             for k in ("traditional", "simplified")}
    if (forms["traditional"] != seg["surface"]
            or any(forms[k].replace(" ", "") != entry[k] for k in forms)):
        raise ValueError("Short units cannot reconstruct both spellings")
    return {**seg, **forms}


def suspect(entry, item):
    """Return field and reason pairs. A questionable example does not cancel its POS."""
    detail = item["detail"]
    forms = (entry["traditional"], entry["simplified"])
    for field in STRINGS:
        text = detail[field]
        if not text:
            continue
        residual = text
        if field in ("collocation", "example"):
            residual = text.replace(forms[1], "", 1)
        if detail["zh"].strip() in LABELS and field in ("zh", "example", "collocation"):
            # A usage code in the paraphrase column can push gloss text into
            # the example and a full sentence into the collocation.
            yield field, "misplaced_label"
        elif FORMAT.search(residual) or "\ufffd" in text:
            yield field, "format_in_text"
        elif LOOP.search(residual):
            yield field, "repetition_loop"
        elif field == "zh" and not HAN.search(text):
            yield field, "non_chinese_paraphrase"
        elif field == "zh" and INCOMPLETE.search(text.strip()):
            yield field, "incomplete_paraphrase"
        elif field == "zh" and len(text) == 32:
            # The bound and paired grammars must stop here, even mid-word.
            yield field, "possible_truncation"
        elif field in ("synonym", "antonym", "classifier") and text in ("暂无", "暂无信息", "不适用", "无对应词"):
            yield field, "empty_relation"
        elif field in ("zh", "example") and any(text.count(x) != text.count(y) for x, y in PAIRS):
            yield field, "unbalanced_punctuation"
        elif field == "example" and re.search(r"[a-z]{3,}", residual):
            yield field, "latin_example"
        elif field == "collocation" and re.fullmatch(r"[a-zA-Z]+\d*", residual):
            yield field, "latin_collocation"
        elif field in ("example", "collocation") and len(forms[1]) > 1 and forms[1] * 2 in text:
            yield field, "adjacent_repetition"
        elif (field in ("example", "collocation") and len(forms[1]) > 1
              and sum(text.count(w) for w in set(forms)) > 1):
            yield field, "repeated_headword"
        elif field == "example" and re.search(r"^[，、]|[，、][。！？]$", text):
            yield field, "unfinished_example"
        elif field == "zh" and (text.strip() in forms or "mixed_paraphrase" in item["issues"]):
            yield field, "circular_paraphrase" if text.strip() in forms else "mixed_paraphrase"
        elif field in ("synonym", "antonym", "classifier") and text.strip() in forms:
            yield field, "self_" + field
        elif field == "classifier" and "unexpected_classifier" in item["issues"]:
            yield field, "unexpected_classifier"
        elif field in ("synonym", "antonym") and detail["synonym"] == detail["antonym"]:
            yield field, "conflicting_relations"
        elif field == "antonym" and text in ("个", "种", "匹", "场", "条", "枚", "瓶", "度"):
            yield field, "possible_classifier_in_antonym"


def screen(row):
    """Only screen the presentation layer. Keep all pending values and the original checks."""
    result, flags = [], list(row["checks"])
    if seg := row.get("segmentation"):
        row = {**row, "segmentation": project_units(row["entry"], seg)}
    notes = notes_for(row)
    pending_uses = list(row.get("pending_uses", []))
    for item in pending_uses:
        flags.append({"kind": "reviewed_analysis", "part": item["part"], "reason": item["reason"]})
    for n in notes:
        flags.append({"kind": "editorial_note", "part": int(n)})
    for index, item in enumerate(row["generated"]):
        if str(item["part"]) in notes:
            pending_uses.append(item)
            continue
        reasons = dict(suspect(row["entry"], item))
        held = {}
        if decisions := reviewed().get(row["id"]):
            for field in STRINGS:
                key = item["part"], item["tag"], item["form"], field, item["detail"][field]
                if key in decisions:
                    held[field] = decisions[key]
                    reasons[field] = "reviewed_field"
        if reasons:
            detail = dict(item["detail"])
            pending = {}
            for field, reason in reasons.items():
                pending[field] = {"value": detail[field], "reason": reason}
                if field in held:
                    pending[field]["note"] = held[field]
                detail[field] = ""
                if not any(f["kind"] == reason and f.get("part") == item["part"] for f in flags):
                    flags.append({"kind": reason, "part": item["part"], "field": field, "use": index})
            item = {**item, "detail": detail, "pending_fields": pending}
        result.append(item)
    if notes:
        row = {**row, "usage_notes": notes, "pending_uses": pending_uses}
    return {**row, "generated": result, "checks": flags}


def totals():
    return {"shown": Counter(), "withheld": Counter(), "reasons": Counter()}


def count_fields(summary, row):
    for item in row.get("pending_uses", []):
        for field in STRINGS:
            if item["detail"][field]:
                summary["withheld"][field] += 1
                summary["reasons"]["reviewed_analysis" if "reason" in item else "editorial_note"] += 1
    for item in row["generated"]:
        for field in STRINGS:
            summary["shown"][field] += bool(item["detail"][field])
        for field, pending in item.get("pending_fields", {}).items():
            summary["withheld"][field] += 1
            summary["reasons"][pending["reason"]] += 1
        for field in item.get("pending_relations", {}):
            summary["withheld"][field] += 1
            summary["reasons"]["positional_relations"] += 1

"""Select the short units first and bind each generated detail to a POS and gloss."""
from copy import deepcopy

from short_units import boundaries
from . import enrich
from .annotation import HERE, system_prompt


def prompt():
    text = (HERE / "layered.md").read_text(encoding="utf-8")
    # Use the same POS guide as in the earlier single-entry experiment.
    pos, _, examples = system_prompt("by_part.md").partition("Return one object")
    text = text.replace("{{pos}}", pos.rstrip())
    text = text.replace("{{examples}}", examples.split("Examples:\n", 1)[1].rstrip())
    for key, values in (("semantic", enrich.SEMANTIC), ("usage", enrich.USAGE), ("domain", enrich.DOMAIN)):
        text = text.replace("{{" + key + "}}", " ".join(values))
    return text


def request(source, key, observations):
    row = source.rows[key]
    plan = enrich.request(source, key, observations)
    if plan is None:
        return None
    data, schema = plan
    fields = {}
    if "units" in data:
        rule = list(boundaries(row[:3], row[3], source.vocabulary))
        data["preferred"] = next(k for k, v in enrich.unit_options(row, source.vocabulary).items()
                                 if v == rule)
        fields["units"] = schema["properties"].pop("units")
        schema["required"].remove("units")
    for profile in schema["$defs"].values():
        for name, size in (("example", 20), ("collocation", 7)):
            profile["properties"][name] = {"anyOf": [
                {"type": "string", "pattern": '^[^~"]{0,%d}~[^~"]{0,%d}$' % (size, size)}, {"const": ""}
            ]}
    definitions = schema.pop("$defs")
    fields["senses"] = schema
    return data, {"type": "object", "properties": fields, "required": list(fields),
                  "additionalProperties": False, "$defs": definitions}


def decode(source, key, raw):
    row = source.rows[key]
    units = enrich.unit_options(row, source.vocabulary)
    fields = {"senses", "units"} if units else {"senses"}
    if not isinstance(raw, dict) or set(raw) != fields or not isinstance(raw["senses"], dict):
        raise ValueError("Invalid senses or short units")
    answer = deepcopy(raw["senses"])
    if "units" in answer:
        raise ValueError("Nested units")
    if units:
        answer["units"] = raw["units"]
    issues = []
    review = answer.get("review")
    if (isinstance(review, list) and len(review) == 2 and review[0] == review[1]
            and review[0] in ("USAGE", "UNCERTAIN")):
        issues.append({"part": None, "issue": "duplicate_review"})
        answer["review"] = review[:1]
    for n, items in answer.items():
        if n in ("review", "units"):
            continue
        if not n.isascii() or not n.isdigit() or not isinstance(items, list):
            raise ValueError("Expected candidates")
        for i, item in enumerate(items):
            if not isinstance(item, dict) or "detail" not in item:
                continue
            detail = item["detail"]
            if not isinstance(detail, dict):
                raise ValueError("Expected profile object")
            for name, maximum in (("frames", 3), ("usage", 5)):
                values = detail.get(name)
                if (not isinstance(values, list) or len(values) > maximum
                        or not all(isinstance(v, str) for v in values)):
                    raise ValueError(f"Invalid {name} array")
                if len(set(values)) != len(values):
                    issues.append({"part": int(n), "index": i, "issue": "duplicate_" + name})
                    detail[name] = list(dict.fromkeys(values))
            for name, limit in (("example", 20), ("collocation", 7)):
                slot = detail.get(name)
                if not isinstance(slot, str) or (slot and (
                        slot.count("~") != 1 or max(map(len, slot.split("~"))) > limit)):
                    raise ValueError("Expected one bounded headword slot")
                if slot and (slot == "~" or any(w in slot for w in row[:2])):
                    issues.append({"part": int(n), "index": i, "issue": "repeated_" + name})
                detail[name] = slot.replace("~", row[1])
    result = enrich.decode(source, key, answer)
    result["alignment_issues"] = issues
    return result

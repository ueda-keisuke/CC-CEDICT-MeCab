"""Constrain one response per entry to cover every nontrivial gloss number."""

import re
from collections import defaultdict

from .annotation import ALIAS, INVENTORY, METADATA, OPAQUE, REFERENCE, validate


def fixed(gloss):
    """Resolve only explicit editorial markers, before sending a request."""
    if gloss.startswith(METADATA):
        return "note"
    if REFERENCE.fullmatch(gloss):
        return "reference"
    if OPAQUE.fullmatch(gloss):
        return ("X.MORPH", "BOUND")
    if re.fullmatch(r"surname [A-Za-z]+", gloss):
        return ("PROPN.NAME.SURNAME", "WORD")
    return None


def options(gloss, multiple):
    tags = list(INVENTORY["tags"])
    forms = list(INVENTORY["forms"])
    if "(bound form)" in gloss:
        forms = ["BOUND"]
        # The editor explicitly supplies a meaning, not just a compound name.
        if "used in " not in gloss:
            tags.remove("X.MORPH")
    elif "(idiom)" in gloss or "(idiom," in gloss:
        forms = ["IDIOM"]
    if gloss.startswith(("classifier for ", "(classifier)", "(classifier used ", "classifier:")):
        tags = [t for t in tags if t.startswith("NOUN.CLF.")]
    if multiple and gloss.startswith(ALIAS):
        tags.append("NOTE")
    return tags + ["DEFER"], forms


def request(entry):
    """Return (input, schema) or None when every part has a fixed disposition."""
    parts, fields = {}, {}
    for number, gloss in entry["parts"].items():
        if fixed(gloss) is not None:
            continue
        parts[number] = gloss
        tags, forms = options(gloss, len(entry["parts"]) > 1)
        fields[number] = {
            "type": "array", "minItems": 1,
            "items": {
                "type": "object", "required": ["tag", "form"], "additionalProperties": False,
                "properties": {
                    "tag": {"type": "string", "enum": tags},
                    "form": {"type": "string", "enum": forms},
                },
            },
        }
    if not parts:
        return None
    fields["review"] = {
        "type": "array", "maxItems": 2,
        "items": {"type": "string", "enum": ["USAGE", "UNCERTAIN"]},
    }
    return {**entry, "parts": parts}, {
        "type": "object", "properties": fields, "required": list(fields),
        "additionalProperties": False,
    }


def normalize(entry, response=None):
    """Reattach rule-handled parts and merge identical candidates across glosses."""
    plan = request(entry)
    if plan is None:
        if response is not None:
            raise ValueError("No model response expected for rule-only entry")
        response = {"review": []}
    elif not isinstance(response, dict) or set(response) != set(plan[1]["required"]):
        raise ValueError("Response keys must match the requested part numbers and review")
    flags = response["review"]
    if (not isinstance(flags, list) or any(f not in ("USAGE", "UNCERTAIN") for f in flags)
            or len(set(flags)) != len(flags)):
        raise ValueError("Invalid review codes")
    review = set(flags)
    groups = defaultdict(list)
    notes, unresolved = [], []
    for number, gloss in entry["parts"].items():
        i = int(number)
        decision = fixed(gloss)
        if decision == "note":
            notes.append(i)
        elif decision == "reference":
            unresolved.append(i)
            review.add("REFERENCE")
        elif decision:
            groups[decision].append(i)
        else:
            items = response[number]
            if not isinstance(items, list) or not items:
                raise ValueError(f"Expected candidates for part {i}")
            tags, forms = options(gloss, len(entry["parts"]) > 1)
            for item in items:
                if (not isinstance(item, dict) or set(item) != {"tag", "form"}
                        or item["tag"] not in tags or item["form"] not in forms):
                    raise ValueError(f"Invalid candidate for part {i}")
                if item["tag"] in ("DEFER", "NOTE"):
                    if len(items) != 1:
                        raise ValueError(f"Conflicting dispositions for part {i}")
                    if item["tag"] == "NOTE":
                        notes.append(i)
                    else:
                        unresolved.append(i)
                        review.add("UNCERTAIN")
                else:
                    groups[item["tag"], item["form"]].append(i)
    result = {
        "analyses": [{"tag": t, "form": f, "parts": indices}
                     for (t, f), indices in groups.items()],
        "notes": notes, "unresolved": unresolved, "review": sorted(review),
    }
    validate(entry, result)
    return result

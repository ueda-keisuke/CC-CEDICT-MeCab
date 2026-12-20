"""Single-entry prompt, response contract and MeCab feature mapping."""

import hashlib
import json
import re
from pathlib import Path

from cedict_to_csv import ENTRY

HERE = Path(__file__).resolve().parent
INVENTORY = json.loads((HERE / "inventory.json").read_text(encoding="utf-8"))
REFERENCE = re.compile(r"(?:(?:old |erhua |unofficial )?variant of|see) [^ ]+\[[^\]]+\]")
OPAQUE = re.compile(r"used in [^ ]+\[[^\]]+\]")
METADATA = ("CL:", "Taiwan pr.", "also pr.")
ALIAS = ("also written ", "also called ", "also known as ", "also translated ",
         "also rendered ", "also abbr.", "also transliterated ")


def parse_entry(line):
    match = ENTRY.fullmatch(line.rstrip("\r\n"))
    if not match:
        raise ValueError(f"Invalid source entry: {line!r}")
    return as_entry(match.groups())


def as_entry(row):
    traditional, simplified, pinyin, definition = row
    parts = definition[:-1].split("/")
    if not all(parts):
        raise ValueError("Empty definition part")
    return {
        "traditional": traditional,
        "simplified": simplified,
        "pinyin": pinyin,
        "parts": {str(i): value for i, value in enumerate(parts, 1)},
    }


def entry_id(entry):
    # Preserve case, source spellings and gloss order. A changed gloss needs review.
    canonical = json.dumps(entry, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:24]


def system_prompt(template="prompt.md"):
    sections = []
    for key in ("tags", "forms", "review"):
        lines = [f"{name}: {desc}" for name, desc in INVENTORY[key].items()]
        sections.append(key + "\n" + "\n".join(lines))
    text = (HERE / template).read_text(encoding="utf-8")
    return text.replace("{{inventory}}", "\n\n".join(sections))


def schema():
    """Portable JSON Schema. Input-dependent constraints are checked locally."""
    def record(**properties):
        return {"type": "object", "properties": properties,
                "required": list(properties), "additionalProperties": False}

    def array(item):
        return {"type": "array", "items": item}

    def choices(name):
        return {"type": "string", "enum": list(INVENTORY[name])}

    numbers = array({"type": "integer"})
    analysis = record(tag=choices("tags"), form=choices("forms"), parts=numbers)
    return record(analyses=array(analysis), notes=numbers, unresolved=numbers,
                  review=array(choices("review")))


def allowed_forms(tag):
    if tag == "X.AFFIX":
        return ("PREFIX", "SUFFIX")
    if tag == "X.MORPH":
        return ("BOUND",)
    if tag == "X.FIXED":
        return ("IDIOM", "PHRASE")
    if tag == "VERB.MAIN":
        return ("WORD", "SEP", "BOUND", "IDIOM", "PHRASE")
    return ("WORD", "BOUND", "IDIOM", "PHRASE")


def features(tag, form):
    """Return f[0:4]. No changes to reading, spellings or definition."""
    if tag not in INVENTORY["tags"] or form not in allowed_forms(tag):
        raise ValueError(f"Incompatible tag/form: {tag}/{form}")
    fields = tag.split(".")
    return tuple(fields + ["*"] * (3 - len(fields)) + [form])


def validate(entry, answer):
    """Reject malformed or incomplete answers, including silent gloss omissions."""
    def require(condition, message):
        if not condition:
            raise ValueError(message)

    def indices(values):
        require(isinstance(values, list) and all(
            type(i) is int and str(i) in entry["parts"] for i in values
        ), f"Invalid part numbers: {values!r}")
        require(len(set(values)) == len(values), "Repeated part number")
        return set(values)

    require(isinstance(answer, dict) and set(answer) == {
        "analyses", "notes", "unresolved", "review"
    }, "Invalid answer fields")
    notes = indices(answer["notes"])
    unresolved = indices(answer["unresolved"])
    review = answer["review"]
    require(isinstance(review, list) and all(
        isinstance(code, str) and code in INVENTORY["review"] for code in review
    ) and len(review) == len(set(review)), "Invalid review codes")
    require(not (notes & unresolved), "Overlapping notes and unresolved")
    require(not unresolved or {"REFERENCE", "UNCERTAIN"}.intersection(review),
            "Unresolved parts need review")
    require("REFERENCE" not in review or unresolved, "Reference needs unresolved parts")
    require(isinstance(answer["analyses"], list), "Expected analyses array")
    seen = set()
    covered = set()
    for item in answer["analyses"]:
        require(isinstance(item, dict) and set(item) == {"tag", "form", "parts"},
                "Invalid analysis fields")
        tag, form = item["tag"], item["form"]
        require(isinstance(tag, str) and isinstance(form, str), "Expected tag/form strings")
        key = features(tag, form)
        require(key not in seen, "Merge duplicate tag/form analyses")
        seen.add(key)
        parts = indices(item["parts"])
        require(parts and not parts.intersection(notes | unresolved),
                "Missing or conflicting analysis evidence")
        covered.update(parts)
        for i in parts:
            gloss = entry["parts"][str(i)]
            if "(bound form)" in gloss:
                require(form == "BOUND", "Bound sense must retain BOUND")
            if OPAQUE.fullmatch(gloss):
                require(tag == "X.MORPH", "Do not inherit a compound's POS")

    require(covered or unresolved, "No lexical evidence or explicit deferral")
    for number, gloss in entry["parts"].items():
        i = int(number)
        require(i in covered or i in notes or i in unresolved, f"Missing part {i}")
        if gloss.startswith(METADATA):
            require(i in notes, f"Part {i} is metadata")
        elif i in notes:
            require(gloss.startswith(ALIAS) and len(entry["parts"]) > 1,
                    f"Part {i} cannot be silently marked as metadata")
        if REFERENCE.fullmatch(gloss):
            require(i in unresolved and "REFERENCE" in review, "Defer bare reference")

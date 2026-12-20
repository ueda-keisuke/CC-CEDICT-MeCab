"""One input per source entry. Keep lexical decisions separate from generated suggestions."""

from corpus.evidence import hints
from short_units import FIXED, aligned, attested_units, boundaries, index_key

from . import by_part
from .annotation import as_entry, system_prompt


SEMANTIC = ("PERSON GROUP ORG PLACE TIME ANIMAL PLANT FOOD BODY OBJECT SUBSTANCE "
            "EVENT PROCESS ACTION MOTION STATE PROPERTY EMOTION COGNITION COMMUNICATION "
            "QUANTITY RELATION ABSTRACT FUNCTION NAME EXPRESSION SOUND OTHER UNKNOWN").split()
USAGE = ("CN TW HK SG REGIONAL DIALECT SPOKEN COLLOQUIAL FORMAL WRITTEN LITERARY "
         "SLANG INTERNET SOCIAL_MEDIA OLD ARCHAIC HISTORICAL FIGURATIVE HONORIFIC "
         "POLITE HUMBLE DEROGATORY VULGAR EUPHEMISTIC RARE").split()
DOMAIN = ("GENERAL LANGUAGE ARTS HISTORY RELIGION LAW POLITICS BUSINESS FINANCE "
          "TECH COMPUTING SCIENCE MATH MEDICINE BIOLOGY FOOD SPORTS MILITARY "
          "GEOGRAPHY EDUCATION OTHER UNKNOWN").split()
FRAMES = "INTR NP DOUBLE CLAUSE SUBJECT_VP OBJECT_VP PP UNKNOWN".split()
STRINGS = {"zh": 48, "example": 64, "collocation": 28, "synonym": 18, "antonym": 18, "classifier": 6}


def prompt():
    text = system_prompt("enrich.md")
    for key, choices in (("semantic", SEMANTIC), ("usage", USAGE), ("domain", DOMAIN)):
        text = text.replace("{{" + key + "}}", " ".join(choices))
    return text


def choices(options):
    return {"type": "string", "enum": options}


def detail_schema(verb):
    props = {
        "semantic": choices(SEMANTIC),
        "frames": ({"type": "array", "minItems": 1, "maxItems": 3, "items": choices(FRAMES)}
                   if verb else {"const": []}),
        "usage": {"type": "array", "maxItems": 5, "items": choices(USAGE)},
        "domain": choices(DOMAIN),
        **{k: {"type": "string", "maxLength": limit} for k, limit in STRINGS.items()},
    }
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


def rich_candidates(base):
    results = []
    for branch in base.get("anyOf", [base]):
        tags = branch["properties"]["tag"]["enum"]
        for kind in ("verb", "other", "skip"):
            allowed = [t for t in tags if kind == (
                "verb" if t == "VERB.MAIN" else "skip" if t in ("NOTE", "DEFER") else "other")]
            if not allowed:
                continue
            props = {**branch["properties"], "tag": choices(allowed)}
            if kind != "skip":
                props["detail"] = {"$ref": "#/$defs/" + kind}
            results.append({**branch, "properties": props, "required": list(props)})
    return {"anyOf": results}


def unit_options(row, vocabulary):
    """Offer only lossless, attested partitions. Bound the number of alternatives."""
    t, s, pin, definition = row
    key = row[:3]
    if len(t) < 3 or not aligned(*key) or FIXED.search(definition):
        return {}
    syllables = pin.split()
    candidates = {t: []}

    def add(cuts):
        if attested_units(key, cuts, vocabulary):
            units = " ".join(t[a:b] for a, b in zip((0, *cuts), (*cuts, len(t))))
            candidates[units] = list(cuts)

    add(boundaries(key, definition, vocabulary))
    for i in range(1, len(t)):
        # Allow the model to consider a 2+1 analysis such as a productive suffix,
        # even if the rule-only proposal was conservative.
        if index_key(t[:i], s[:i], " ".join(syllables[:i])) in vocabulary:
            add([i])
        if len(candidates) >= 8:
            break
    return candidates if len(candidates) > 1 else {}


def request(source, key, observations):
    row = source.rows[key]
    plan = by_part.request(as_entry(row))
    if plan is None:
        return None
    data, schema = plan
    if observed := hints(observations):
        data["observed"] = observed
    fields = schema["properties"]
    for n in data["parts"]:
        fields[n]["items"] = rich_candidates(fields[n]["items"])
        fields[n]["maxItems"] = 4
    review = fields.pop("review")
    units = unit_options(row, source.vocabulary)
    if units:
        data["units"] = list(units)
        fields["units"] = choices(list(units))
    fields["review"] = review
    schema["required"] = list(fields)
    schema["$defs"] = {"verb": detail_schema(True), "other": detail_schema(False)}
    return data, schema


def check_choices(values, allowed, maximum):
    return (isinstance(values, list) and len(values) <= maximum
            and all(isinstance(v, str) and v in allowed for v in values)
            and len(set(values)) == len(values))


def check_detail(detail, tag, form, row):
    if (not isinstance(detail, dict) or set(detail) != {"semantic", "frames", "usage", "domain", *STRINGS}
            or detail["semantic"] not in SEMANTIC or detail["domain"] not in DOMAIN
            or not check_choices(detail["usage"], USAGE, 5)
            or not check_choices(detail["frames"], FRAMES, 3)
            or bool(detail["frames"]) != (tag == "VERB.MAIN")
            or any(not isinstance(detail[k], str) or len(detail[k]) > limit
                   or any(not c.isprintable() for c in detail[k]) for k, limit in STRINGS.items())):
        raise ValueError("Invalid detail fields or values")
    # Keep usable POS decisions when a generated suggestion needs checking.
    issues = []
    for k in ("example", "collocation"):
        if detail[k] and not any(w in detail[k] for w in row[:2]):
            issues.append("absent_headword_" + k)
    if not detail["zh"]:
        issues.append("missing_paraphrase")
    elif any(marker in detail["zh"] for marker in ("～", "~", "例：", "例如：", "synonym:")):
        issues.append("mixed_paraphrase")
    if "UNKNOWN" in detail["frames"] and len(detail["frames"]) > 1:
        issues.append("inconsistent_frames")
    if detail["classifier"] and not tag.startswith("NOUN."):
        issues.append("unexpected_classifier")
    for k in ("synonym", "antonym"):
        if detail[k] in row[:2]:
            issues.append("self_" + k)
    if detail["synonym"] and detail["synonym"] == detail["antonym"]:
        issues.append("conflicting_relations")
    if len(row[0]) < 2 and form in ("SEP", "IDIOM", "PHRASE"):
        issues.append("impossible_form")
    return issues


def decode(source, key, response=None):
    """Validate every gloss. Output the source ID and part-scoped details."""
    row = source.rows[key]
    entry = as_entry(row)
    facts = source.facts(key)
    links = source.redirects(key)
    result = {"id": key, "entry": entry, "explicit": facts, "redirects": links, "generated": []}
    if response is None:
        result["pos"] = by_part.normalize(entry)
        return result
    plan = by_part.request(entry)
    if plan is None:
        raise ValueError("Unexpected model response for a fixed entry")
    units = unit_options(row, source.vocabulary)
    expected = set(plan[1]["required"]) | ({"units"} if units else set())
    if not isinstance(response, dict) or set(response) != expected:
        raise ValueError("Missing or extra gloss, review, or units field")
    short = {"review": response["review"]}
    for n in plan[0]["parts"]:
        items = response[n]
        if not isinstance(items, list) or not 1 <= len(items) <= 4:
            raise ValueError("Expected one to four candidates per gloss")
        short[n] = []
        for index, item in enumerate(items):
            if (not isinstance(item, dict) or not isinstance(item.get("tag"), str)
                    or not isinstance(item.get("form"), str)):
                raise ValueError("Expected tag and form")
            tag, form = item["tag"], item["form"]
            candidate = {"tag": tag, "form": form}
            skip = tag in ("DEFER", "NOTE")
            if set(item) != ({"tag", "form"} if skip else {"tag", "form", "detail"}):
                raise ValueError("Missing or extra candidate fields")
            if item in items[:index]:
                raise ValueError("Repeated identical candidate")
            repeated = candidate in short[n]
            if not repeated:
                short[n].append(candidate)
            if not skip:
                issues = check_detail(item["detail"], tag, form, row)
                if repeated:
                    # A single gloss can include multiple interpretations with
                    # the same POS. Preserve both without duplicating its CSV row.
                    issues.append("same_pos_alternative")
                result["generated"].append({"part": int(n), **item, "issues": issues})
    result["pos"] = by_part.normalize(entry, short)
    if units:
        value = response["units"]
        if not isinstance(value, str) or value not in units:
            raise ValueError("Unsupported segmentation")
        protected = any(a["form"] == "IDIOM" for a in result["pos"]["analyses"])
        rule = list(boundaries(row[:3], row[3], source.vocabulary))
        result["segmentation"] = {"surface": value, "cuts": units[value], "rule_cuts": rule,
                                  "blocked": bool(protected and units[value])}
    return result


def references(record, records):
    """Derive suggestions offline. Never replace a source reading or a gloss."""
    result = []
    for n, link in record["redirects"].items():
        if link["state"] != "linked":
            continue
        target = records.get(link["path"][-1])
        if not target:
            continue
        for item in target["pos"]["analyses"]:
            result.append({"part": int(n), "target": target["id"], "tag": item["tag"],
                           "form": item["form"], "target_parts": item["parts"]})
    return result

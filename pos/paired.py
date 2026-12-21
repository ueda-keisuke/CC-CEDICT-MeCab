"""One Mandarin reading and its two source spellings per independent Qwen request."""

import re
import unicodedata
from functools import lru_cache
from itertools import combinations

from corpus.evidence import hints
from short_units import aligned, boundaries, index_key
from . import bound, by_part, enrich
from .annotation import INVENTORY, allowed_forms, as_entry, system_prompt
from .cache import pack
from .quality import curate
from .variants import verified

FIELDS = ("semantic", "frames", "usage", "domain", *enrich.STRINGS)
RELATIONS = {"近义词": "synonym", "反义词": "antonym", "量词": "classifier"}
BASE_FIELDS = FIELDS[:-len(RELATIONS)]
KINDS = {
    "VARIANT": None, "SHORT": None, "SEE": "", "UNSURE": "", "META": "",
    "BOUND": "X.MORPH/BOUND", "SURNAME": "PROPN.NAME.SURNAME",
}
PLACE_ENDINGS = {("縣", "县", "Xian4"), ("區", "区", "Qu1"),
                 ("市", "市", "Shi4"), ("省", "省", "Sheng3")}
AUTONOMOUS = (("縣", "县", "Xian4", "county"), ("區", "区", "Qu1", "region"),
              ("州", "州", "Zhou1", "prefecture"))
PLACE_KINDS = {"縣": "county", "區": "district|region", "市": "city|municipality",
               "省": "province", "州": "prefecture", "島": "island", "河": "river", "江": "river"}
OTHER_ENDINGS = (("島", "岛", "Dao3"), ("河", "河", "He2"), ("江", "江", "Jiang1"),
                 ("礦區", "矿区", "Kuang4 qu1"), ("管理區", "管理区", "Guan3 li3 Qu1"))


def prompt():
    text = system_prompt("paired.md")
    for key, values in (("semantic", enrich.SEMANTIC), ("usage", enrich.USAGE), ("domain", enrich.DOMAIN)):
        text = text.replace("{{" + key + "}}", " ".join(values))
    return text


def label(tag, form):
    return tag if form == "WORD" or tag in ("NOTE", "DEFER") else tag + "/" + form


@lru_cache(maxsize=2)
def proposals(single):
    return [""] + [label(t, f) for t in INVENTORY["tags"] for f in allowed_forms(t)
                   if not single or f not in ("SEP", "PHRASE", "IDIOM")]


def split_parts(entry):
    parts, check = {}, {}
    for n, gloss in entry["parts"].items():
        (parts if by_part.fixed(gloss) is None else check)[n] = gloss
    return parts, check


def payload(source, key, evidence):
    row = source.rows[key]
    entry = as_entry(row)
    parts, check = split_parts(entry)
    data = {**entry, "parts": parts}
    if check:
        data["check"] = check
    if observed := hints(evidence):
        data["observed"] = observed
    if units := enrich.unit_options(row, source.vocabulary):
        cuts = list(boundaries(row[:3], row[3], source.vocabulary))
        data.update(units=list(units), preferred=next(k for k, v in units.items() if v == cuts))
    return data


def grammar(data, *, legacy_text=False, limit=4):
    """Bind the numbered classification and its detail, with no repeated field names."""
    if limit not in (1, 4, None):
        raise ValueError("Expected four labels, one label for recovery, or a legacy grammar")
    multiple = len(data["parts"]) + len(data.get("check", {})) > 1
    rules = tuple((n, *map(tuple, by_part.options(gloss, multiple))) for n, gloss in data["parts"].items())
    return _grammar(rules, tuple(data.get("check", ())), tuple(data.get("units", ())),
                    len(data["traditional"]) == 1, legacy_text, None if legacy_text else limit)


def relations(classifier):
    """Name the sparse relation fields so a missing synonym cannot shift a classifier."""
    names = list(RELATIONS) if classifier else list(RELATIONS)[:-1]
    choices = [pack("{}")]
    for count in range(1, len(names) + 1):
        for group in combinations(names, count):
            fields = [pack(("," if i else "{") + pack(key) + ":") + " " + RELATIONS[key]
                      for i, key in enumerate(group)]
            choices.append(" ".join(fields + [pack("}")]))
    return " | ".join(choices)


@lru_cache(maxsize=128)
def _grammar(parts, check, units, single, legacy_text, limit):
    definitions = bound.definitions()
    if not legacy_text:
        # A JSON string can itself contain half an array or the model's
        # commentary. Keep Latin names available in definitions. In examples
        # the source spelling (including any Latin letters) replaces the slot.
        definitions["char"] = r'[\u3400-\u9FFF\uF900-\uFAFFA-Za-z0-9〇，、；（）《》「」“”·—％%./ +\x2D]'
        definitions["sentence"] = r'[\u3400-\u9FFF\uF900-\uFAFF0-9〇，、·]'
        definitions["example"] = definitions["example"].replace("char{", "sentence{")
        definitions["word"] = r'[\u3400-\u9FFF\uF900-\uFAFF0-9〇]'
    rules = {"root": "", "review": definitions["review"]}
    end = []
    if check:
        rules["proposal"] = bound.one_of(proposals(single))
        choices = []
        for kind, value in KINDS.items():
            if value is None:
                choices.append(pack("[" + pack(kind) + ",") + " proposal " + pack("]"))
            else:
                choices.append(pack(pack([kind, value])))
        rules["audit"] = " | ".join(choices)
        end.append(pack(("," if parts else "") + '"check":{'))
        for i, n in enumerate(check):
            end.extend([pack(("," if i else "") + pack(n) + ":"), "audit"])
        end.append(pack("}"))
    end.extend([pack((',' if check or parts else '') + '"review":'), "review"])
    if units:
        end.extend([pack(',"units":'), bound.one_of(units)])
    end.append(pack(',"details":['))
    if not parts:
        rules["root"] = " ".join([pack("{"), *end, pack("]}")])
    else:
        rules["root"] = pack("{" + pack(parts[0][0]) + ":[") + " p" + parts[0][0] + " " + pack("]}")
        rules.update((k, v) for k, v in definitions.items() if k not in ("verb", "other"))
        for field in RELATIONS.values():
            rules[field] = rules[field].replace("word{0,", "word{1,")
        rules["relations"] = relations(False)
        rules["nominal"] = relations(True)
        for kind in ("verb", "noun", "other"):
            fields = ["semantic", "frames" if kind == "verb" else pack("[]"), "usages",
                      "domain", "zh", "example", "collocation", "nominal" if kind == "noun" else "relations"]
            rules[kind] = (f" {pack(',')} ").join(fields)
    ids = {}
    for i, (n, tags, forms) in enumerate(parts):
        branches, special = [], []
        for tag in tags:
            skip = tag in ("NOTE", "DEFER")
            for form in forms[:1] if skip else allowed_forms(tag):
                if form not in forms or (not skip and single and form in ("SEP", "IDIOM", "PHRASE")):
                    continue
                text = label(tag, form)
                ident = ids.setdefault(text, len(ids))
                rules[f"open{ident}"] = pack(pack(text))
                kind = "verb" if tag == "VERB.MAIN" else "noun" if tag.startswith("NOUN.COMMON") else "other"
                close = pack(pack(text) + "]") if skip else " ".join(
                    [pack(pack(text) + ","), kind, pack("]")])
                rules[f"close{ident}"] = close
                if skip:
                    special.append(f"open{ident} last{n} close{ident}")
                else:
                    branches.append(f"open{ident} next{n} close{ident}")
        # A note or deferral can only stand alone, never follow a real tag.
        if branches:
            rules["tags" + n] = " | ".join(branches)
            special.append("tags" + n)
        rules["p" + n] = " | ".join(special)
        if i + 1 < len(parts):
            following = parts[i+1][0]
            tail = [pack("]," + pack(following) + ":["), "p" + following, pack(",")]
        else:
            tail = [pack("]"), *end]
        # After the last label for this part, open the next part. Its details
        # close before this one, as in the original POS-first grammar.
        header = pack("[" + n + ",")
        rules["last" + n] = " ".join([*tail, header])
        if branches and limit is None:
            rules["next" + n] = f'"," tags{n} "," {header} | last{n}'
        elif branches:
            # Unroll the former recursive list. A model that starts enumerating
            # the inventory must still close the list and complete each profile.
            current = "next" + n
            for depth in range(2, limit + 1):
                child = f"tags{n}depth{depth}"
                rules[current] = f'"," {child} "," {header} | last{n}'
                current = f"next{n}depth{depth}"
                rules[child] = rules["tags" + n].replace(" next" + n + " ", " " + current + " ")
            rules[current] = "last" + n
    return "".join(f"{name} ::= {value}\n" for name, value in rules.items())


def request(source, key, observations):
    data = payload(source, key, observations)
    return data, grammar(data)


def audit(entry, raw):
    """Keep Qwen's opinion on references separate from the actual CC-CEDICT source."""
    check = split_parts(entry)[1]
    if not isinstance(raw, dict) or set(raw) != set(check):
        raise ValueError("Missing or unexpected editorial part")
    decisions = {}
    for n, item in raw.items():
        if (not isinstance(item, list) or len(item) != 2 or not all(isinstance(v, str) for v in item)
                or item[0] not in KINDS):
            raise ValueError("Malformed editorial judgment")
        kind, proposal = item
        required = KINDS[kind]
        if (proposal != required if required is not None else proposal not in proposals(len(entry["traditional"]) == 1)):
            raise ValueError("Invalid editorial POS proposal")
        fixed = by_part.fixed(check[n])
        agree = {"reference": ("VARIANT", "SHORT", "SEE"), "note": ("META",),
                 ("X.MORPH", "BOUND"): ("BOUND",), ("PROPN.NAME.SURNAME", "WORD"): ("SURNAME",)}
        decisions[n] = {"kind": kind, "proposal": proposal, "consistent": kind in agree[fixed]}
    return decisions


def named_in_gloss(a, b):
    """Check the romanized name and the kind of place in every original gloss."""
    kind = PLACE_KINDS.get(b["traditional"][-1])
    if (not kind or not a["pinyin"][0].isupper()
            or not 2 <= len(a["traditional"]) == len(a["simplified"]) == len(a["pinyin"].split())):
        return False
    name = re.sub("[1-5 ]", "", a["pinyin"]).lower()
    for gloss in b["parts"].values():
        start = re.match(r"([A-Z][A-Za-z'’\-]*)\b", gloss)
        if (not start or re.sub("['’-]", "", start[1]).lower() != name
                or not re.search(rf"\b(?:{kind})\b", gloss, re.I)):
            return False
    return bool(b["parts"])


def short_place(a, b):
    """Require the same shortening in both scripts and in the numbered reading."""
    t, s, p = a["traditional"], a["simplified"], a["pinyin"]
    tt, ss, pp = b["traditional"], b["simplified"], b["pinyin"]
    if any((t + x, s + y, p + " " + z) == (tt, ss, pp) for x, y, z in PLACE_ENDINGS):
        return True
    if any((t + x, s + y, p + " " + z) == (tt, ss, pp) for x, y, z in OTHER_ENDINGS):
        return named_in_gloss(a, b)
    for x, y, z, kind in AUTONOMOUS:
        if not (tt.endswith("自治" + x) and ss.endswith("自治" + y)
                and pp.endswith(" Zi4 zhi4 " + z.lower())
                and any("autonomous " + kind in g.lower() for g in b["parts"].values())):
            continue
        # 三江 and 三江縣 can both refer to 三江侗族自治縣. Match only
        # an explicit prefix, with or without the same administrative suffix.
        if t.endswith(x) and s.endswith(y) and p.endswith(" " + z):
            t, s, p = t[:-1], s[:-1], p.removesuffix(" " + z)
        return (2 <= len(t) == len(s) == len(p.split()) <= len(tt) - 3
                and len(tt) == len(ss) == len(pp.split())
                and tt.startswith(t) and ss.startswith(s) and pp.startswith(p + " "))
    return False


def single_change(a, b, vocabulary):
    """Find a one-character substitution with both readings independently attested."""
    if not aligned(*a) or not aligned(*b) or len(a[0]) < 2 or len(a[0]) != len(b[0]):
        return None
    first = list(zip(a[0], a[1], a[2].split(), strict=True))
    second = list(zip(b[0], b[1], b[2].split(), strict=True))
    changes = [i for i, (x, y) in enumerate(zip(first, second)) if x != y]
    if len(changes) != 1:
        return None
    i, = changes
    if first[i][:2] == second[i][:2] or not all(
            index_key(*part) in vocabulary for part in (first[i], second[i])):
        return None
    return i


def direct_target(record, records, n):
    """A single hop to one unflagged reading, without conflicting tags."""
    decision = record["editorial"][n]
    link = record["redirects"].get(n)
    if not decision["consistent"] or not link or link["state"] != "linked" or len(link["path"]) != 1:
        return None
    target = records.get(link["path"][0])
    if (not target or target["pos"]["review"] or target.get("pending_uses")
            or len(target["pos"]["analyses"]) != 1):
        return None
    item = target["pos"]["analyses"][0]
    if decision["proposal"] and decision["proposal"] != label(item["tag"], item["form"]):
        return None
    return target


def place_references(record, records):
    """西安 can mean a city or a district. Share only the agreed lexical class."""
    checks = record["editorial"]
    if set(record["pos"]["review"]) != {"REFERENCE"} or checks.keys() != record["redirects"].keys():
        return None
    proposed = any(c["kind"] == "SHORT" for c in checks.values())
    targets = []
    for n, decision in checks.items():
        if ((decision["kind"], decision["proposal"]) not in (("SHORT", "PROPN.NAME.PLACE"), ("SEE", ""))
                or record["explicit"][n]["links"][0]["relation"] != "see"):
            return None
        target = direct_target(record, records, n)
        if not target or not short_place(record["entry"], target["entry"]):
            return None
        if not proposed and not named_in_gloss(record["entry"], target["entry"]):
            return None
        item, = target["pos"]["analyses"]
        if (item["tag"], item["form"]) != ("PROPN.NAME.PLACE", "WORD"):
            return None
        targets.append(target["id"])
    return {"parts": list(map(int, checks)), "targets": targets, "tag": "PROPN.NAME.PLACE",
            "form": "WORD", "basis": "place_references" if proposed else "place_gloss"}


def supported_reference(record, records):
    """Propose a CSV tag only on agreement with unambiguous direct targets.

    Never rewrite the unresolved source part or borrow a target's reading.
    """
    if (record["pos"]["analyses"] or not record.get("editorial")
            or record["editorial"].keys() != record["entry"]["parts"].keys()
            or "UNCERTAIN" in record["pos"]["review"]):
        return None
    if len(record["editorial"]) > 1:
        return place_references(record, records)
    (n, decision), = record["editorial"].items()
    if not (target := direct_target(record, records, n)):
        return None
    item, = target["pos"]["analyses"]
    relation = record["explicit"][n]["links"][0]["relation"]
    a, b = record["entry"], target["entry"]
    basis = "pos_agreement"
    if decision["kind"] == "VARIANT" and relation == "erhua variant of":
        if (len(b["traditional"]) < 2 or item["form"] in ("BOUND", "PREFIX", "SUFFIX")
                or a["traditional"] != b["traditional"] + "兒"
                or a["simplified"] != b["simplified"] + "儿"
                or a["pinyin"] != b["pinyin"] + " r5"):
            return None
        basis = "erhua_variant"
    elif decision["kind"] == "VARIANT":
        if (relation not in ("variant of", "old variant of", "unofficial variant of")
                or a["pinyin"] != b["pinyin"]):
            return None
        if not decision["proposal"]:
            proof = verified().get(record["id"])
            if proof and proof[0] == target["id"]:
                basis = "unihan_variant"
            elif relation != "variant of":
                return None
            elif any(a[k] == b[k] for k in ("traditional", "simplified")):
                basis = "shared_variant"
            elif "substitution_index" in record:
                basis = "aligned_variant"
            else:
                return None
    elif decision["kind"] == "SEE":
        if relation != "see":
            return None
        if (item["tag"] == "PROPN.NAME.PLACE" and item["form"] == "WORD"
                and set(record["pos"]["review"]) == {"REFERENCE"}
                and short_place(a, b) and named_in_gloss(a, b)):
            basis = "place_gloss"
        elif ("substitution_index" in record and len(a["traditional"]) >= 4
              and item["form"] == "IDIOM" and any("(idiom)" in g for g in b["parts"].values())):
            basis = "idiom_reference"
        else:
            return None
    elif decision["kind"] == "SHORT":
        if (relation != "see" or decision["proposal"] != "PROPN.NAME.PLACE"
                or not short_place(a, b)):
            return None
    else:
        return None
    return {"part": int(n), "target": target["id"], "tag": item["tag"], "form": item["form"], "basis": basis}


def decode(source, key, raw):
    """Restore the full profile names and validate with the existing lexical contract."""
    if not isinstance(raw, dict):
        raise ValueError("Expected a paired object")
    row = source.rows[key]
    entry = as_entry(row)
    parts, check = split_parts(entry)
    units = enrich.unit_options(row, source.vocabulary)
    expected = set(parts) | {"review", "details"}
    if units:
        expected.add("units")
    if check:
        expected.add("check")
    if set(raw) != expected or not isinstance(raw["details"], list):
        raise ValueError("Missing or unexpected field for a paired entry")
    if not enrich.check_choices(raw["review"], ("USAGE", "UNCERTAIN"), 2):
        raise ValueError("Invalid review")
    if units and (not isinstance(raw["units"], str) or raw["units"] not in units):
        raise ValueError("Unknown short-unit choice")
    normalized = {"review": raw["review"], "profiles": []}
    if units:
        normalized["units"] = raw["units"]
    stack = list(raw["details"])
    ambiguous_columns = []
    issues = []
    for n, gloss in parts.items():
        group = raw[n]
        if not isinstance(group, list) or not 1 <= len(group) <= 4:
            raise ValueError("Expected one to four classifications")
        normalized[n] = []
        seen = set()
        for index, item in enumerate(group):
            if not isinstance(item, str) or not stack:
                raise ValueError("Missing candidate or detail")
            profile = stack.pop()
            if (not isinstance(profile, list) or len(profile) < 2 or type(profile[0]) is not int
                    or profile[:2] != [int(n), item]):
                raise ValueError("Mismatched detail")
            if len(group) > 1 and item not in ("NOTE", "DEFER"):
                # Compare the complete raw row before normalizing any text. A
                # second sense with the same tag can have a distinct profile.
                key_text = pack(profile)
                if key_text in seen:
                    issues.append({"part": int(n), "index": index, "issue": "duplicate_profile"})
                    continue
                seen.add(key_text)
            tag, _, form = item.partition("/")
            detail = None
            if tag in ("NOTE", "DEFER"):
                form = by_part.options(gloss, len(entry["parts"]) > 1)[1][0]
                if len(profile) != 2:
                    raise ValueError("Unexpected profile for a deferral")
            else:
                form = form or "WORD"
                if len(profile) == 3 + len(BASE_FIELDS):
                    extra = profile[-1]
                    if (not isinstance(extra, dict) or set(extra) - RELATIONS.keys()
                            or not all(isinstance(t, str) and t for t in extra.values())
                            or ("量词" in extra and not tag.startswith("NOUN.COMMON"))):
                        raise ValueError("Invalid named relations")
                    detail = dict(zip(BASE_FIELDS, profile[2:-1], strict=True))
                    detail.update((field, extra.get(zh, "")) for zh, field in RELATIONS.items())
                elif len(profile) == 2 + len(FIELDS):
                    # The first 160 answers used three positional relation fields.
                    detail = dict(zip(FIELDS, profile[2:], strict=True))
                else:
                    raise ValueError("Incomplete profile")
                for field in ("zh", "example", "collocation"):
                    text = detail[field]
                    if isinstance(text, str) and not text.isprintable():
                        # JSON allows full-width newspaper spacing. Keep the raw
                        # answer, normalize only Unicode space separators (not controls).
                        detail[field] = "".join(" " if unicodedata.category(c) == "Zs" else c for c in text)
                        if detail[field] != text:
                            issues.append({"part": int(n), "field": field, "issue": "unicode_space"})
                ambiguous_columns.append(len(profile) == 2 + len(FIELDS) and bool(detail["antonym"]))
            if item != label(tag, form):
                raise ValueError("Invalid label encoding")
            candidate = {"tag": tag, "form": form}
            normalized[n].append(candidate)
            normalized["profiles"].append({"part": int(n), **candidate, "detail": detail})
    if stack:
        raise ValueError("Extra profile")
    normalized["profiles"].reverse()
    if parts:
        record = bound.decode(source, key, normalized)
        record["alignment_issues"].extend(issues)
        for use, ambiguous in zip(record["generated"], ambiguous_columns, strict=True):
            if ambiguous:
                # An apparent antonym in the pilot was often the noun's classifier.
                # Keep all three original values available without guessing the order.
                detail = use["detail"]
                use["pending_relations"] = {k: detail[k] for k in RELATIONS.values() if detail[k]}
                detail.update(dict.fromkeys(RELATIONS.values(), ""))
                use["issues"].append("positional_relations")
    else:
        record = enrich.decode(source, key)
        pos = record["pos"]
        pos["review"] = sorted(set(pos["review"]) | set(raw["review"]))
        if units:
            record["segmentation"] = {
                "surface": raw["units"], "cuts": units[raw["units"]],
                "rule_cuts": list(boundaries(row[:3], row[3], source.vocabulary)), "blocked": False,
            }
    if check:
        record["editorial"] = audit(entry, raw["check"])
        link = record["redirects"].get("1")
        if len(entry["parts"]) == 1 and link and link["state"] == "linked" and len(link["path"]) == 1:
            dest = source.rows[link["path"][0]]
            index = single_change(row[:3], dest[:3], source.vocabulary)
            if index is not None:
                record["substitution_index"] = index
    return curate(record)

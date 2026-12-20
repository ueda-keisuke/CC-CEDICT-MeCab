"""GBNF pairs every POS choice with a mandatory profile in reverse order.

A path that chooses candidate A and then B emits the corresponding detail
headers B and then A. This is the same nesting as balanced parentheses.
The model cannot skip a difficult gloss, reorder labels or invent a new ID.
"""

from . import by_part, enrich, layered
from .annotation import HERE, as_entry, system_prompt
from .cache import pack


def prompt():
    extra = (HERE / "bound.md").read_text(encoding="utf-8")
    for key, values in (("semantic", enrich.SEMANTIC), ("usage", enrich.USAGE), ("domain", enrich.DOMAIN)):
        extra = extra.replace("{{" + key + "}}", " ".join(values))
    return system_prompt("by_part.md") + extra


def one_of(values):
    return "(" + " | ".join(pack(pack(v)) for v in values) + ")"


def definitions():
    rules = {
        "char": r'[^"\\~～\x00-\x1F:：。！？]',
        "word": r'[a-zA-Z0-9\u3400-\u9FFF]',
        "slot": '("~" | "～")',
        "semantic": one_of(enrich.SEMANTIC),
        "domain": one_of(enrich.DOMAIN),
        "frame": one_of(enrich.FRAMES),
        "usage": one_of(enrich.USAGE),
        "review": one_of([[], ["USAGE"], ["UNCERTAIN"], ["USAGE", "UNCERTAIN"],
                          ["UNCERTAIN", "USAGE"]]),
        "frames": '"[" frame ("," frame){0,2} "]"',
        "usages": '"[" (usage ("," usage){0,4})? "]"',
    }
    quote = pack('"')
    rules["zh"] = quote + ' char{1,32} ' + quote
    rules["example"] = quote + ' (char{0,19} slot char{0,19} [。！？])? ' + quote
    rules["collocation"] = quote + ' (word{1,7} slot word{0,7} | slot word{1,7})? ' + quote
    for name in ("synonym", "antonym", "classifier"):
        rules[name] = f"{quote} word{{0,{enrich.STRINGS[name]}}} {quote}"
    for name, frames in (("verb", "frames"), ("other", pack("[]"))):
        props = {"semantic": "semantic", "frames": frames, "usage": "usages",
                 "domain": "domain", **{k: k for k in enrich.STRINGS}}
        fields = [pack(("," if i else "{") + pack(k) + ":") + " " + v
                  for i, (k, v) in enumerate(props.items())]
        rules[name] = " ".join([*fields, pack("}")])
    return rules


def grammar(data, entry):
    parts = list(data["parts"])
    rules = {"root": pack("{" + pack(parts[0]) + ":[") + f" p{parts[0]} " + pack("]}"),
             **definitions()}
    choices = {}
    for i, n in enumerate(parts):
        branches = []
        base = by_part.candidate_schema(data["parts"][n], len(entry["parts"]) > 1)
        for variant in base.get("anyOf", [base]):
            fields = variant["properties"]
            for tag in fields["tag"]["enum"]:
                for form in fields["form"]["enum"]:
                    candidate = pack({"tag": tag, "form": form})
                    ident = choices.setdefault(candidate, len(choices))
                    rules[f"open{ident}"] = pack(candidate)
                    kind = "verb" if tag == "VERB.MAIN" else "other"
                    if tag in ("NOTE", "DEFER"):
                        kind = pack("null")
                    rules[f"close{ident}"] = " ".join((pack(candidate[1:-1] + ',"detail":'), kind, pack("}")))
                    branches.append(f"open{ident} next{n} close{ident}")
        rules["p" + n] = " | ".join(branches)
        if i + 1 < len(parts):
            following = parts[i+1]
            tail = [pack("]," + pack(following) + ":["), "p" + following, pack(",")]
        else:
            tail = [pack('],"review":'), "review"]
            if "units" in data:
                tail.extend((pack(',"units":'), one_of(data["units"])))
            tail.append(pack(',"profiles":['))
        header = pack('{"part":' + n + ',')
        rules["next" + n] = '("," p' + n + ' "," | ' + " ".join(tail) + ") " + header
    return "".join(f"{name} ::= {rule}\n" for name, rule in rules.items())


def request(source, key, observations):
    plan = layered.request(source, key, observations)
    if plan is None:
        return None
    data, _ = plan
    return data, grammar(data, as_entry(source.rows[key]))


def decode(source, key, raw):
    entry = as_entry(source.rows[key])
    plan = by_part.request(entry)
    if plan is None:
        raise ValueError("Unexpected response for a fixed record")
    uses = plan[0]["parts"]
    units = enrich.unit_options(source.rows[key], source.vocabulary)
    expected = set(uses) | {"profiles", "review"} | ({"units"} if units else set())
    if (not isinstance(raw, dict) or set(raw) != expected or not isinstance(raw["profiles"], list)
            or any(not isinstance(raw[n], list) or not 1 <= len(raw[n]) <= 4 for n in uses)):
        raise ValueError("Missing or extra gloss, units or profiles")
    stack = list(raw["profiles"])
    answer = {"senses": {"review": raw["review"]}}
    if units:
        answer["units"] = raw["units"]
    for n in uses:
        grouped = []
        for item in raw[n]:
            if (not isinstance(item, dict) or set(item) != {"tag", "form"}
                    or not stack or not isinstance(stack[-1], dict)):
                raise ValueError("Missing profile or malformed candidate")
            profile = stack.pop()
            if (type(profile.get("part")) is not int or profile["part"] != int(n)
                    or set(profile) != {"part", "tag", "form", "detail"}
                    or any(item[k] != profile[k] for k in item)):
                raise ValueError("Mismatched profile identity")
            detail = profile["detail"]
            if isinstance(detail, dict):
                detail = dict(detail)
                for name in ("example", "collocation"):
                    field = detail.get(name)
                    if isinstance(field, str) and "~" not in field:
                        detail[name] = field.replace("～", "~")
            grouped.append(item if detail is None else {**item, "detail": detail})
        answer["senses"][n] = grouped
    if stack:
        raise ValueError("Unexpected additional profile")
    return layered.decode(source, key, answer)

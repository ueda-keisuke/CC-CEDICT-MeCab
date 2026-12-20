"""Facts already in the CC-CEDICT export. No semantic guesses or model calls."""
import json
import re
from collections import Counter

from cedict_to_csv import read_entries
from short_units import vocabulary_for

from .annotation import HERE, REFERENCE, as_entry, entry_id
from .by_part import fixed

# Keep offsets for labels that only qualify the second half of a gloss.
LABELS = {
    "region": ("Tw", "HK", "PRC", "Mainland", "Singapore", "Malaysia"),
    "variety": ("dialect", "Cantonese", "Taiwanese", "Hokkien"),
    "register": ("literary", "coll.", "slang", "Internet slang", "formal",
                 "polite", "derog.", "honorific", "vulgar", "humble", "euph."),
    "era": ("old", "archaic", "historical", "neologism", "dated", "obsolete"),
    "usage": ("lit.", "fig.", "lit. and fig.", "bound form", "idiom", "proverb",
              "saying", "loanword", "onom.", "prefix", "suffix", "attributive"),
    "domain": ("computing", "math.", "law", "finance", "economics", "medicine", "TCM",
               "biology", "botany", "anatomy", "geology", "astronomy", "music", "military",
               "linguistics", "physics", "chemistry", "sports", "Buddhism", "religion"),
}
LABEL_TYPE = {s: group for group, labels in LABELS.items() for s in labels}
# In the v1 export a single spelling denotes identical traditional/simplified forms.
LINK = re.compile(r"([^\s,:;、()|\[\]]+)(?:\|([^\s,:;、()|\[\]]+))?\[([^\]]+)\]")
PRON = re.compile(r"(?:Taiwan pr\.|also pr\.)\s*(\[[^\]]+\](?:,\s*\[[^\]]+\])*)")
RELATIONS = ("old variant of", "unofficial variant of", "erhua variant of", "variant of",
             "see also", "see", "used in", "erhua form of", "abbr. for", "also written",
             "also called", "same as", "short for", "contracted form of")


def explicit(gloss, ids):
    """Keep raw qualifiers in the original part. Never interpret 'lit.' as literary."""
    facts = {}
    labels = [{"kind": LABEL_TYPE[m[1]], "value": m[1], "start": m.start()}
              for m in re.finditer(r"\(([^()]+)\)", gloss) if m[1] in LABEL_TYPE]
    if labels:
        facts["labels"] = labels
    pronunciations = []
    for m in PRON.finditer(gloss):
        pronunciations.append({"kind": "Taiwan" if m[0].startswith("Taiwan") else "also",
                               "values": re.findall(r"\[([^\]]+)\]", m[1]), "start": m.start()})
    if pronunciations:
        facts["pronunciations"] = pronunciations
    links = []
    last = 0
    for m in LINK.finditer(gloss):
        t, s, p = m.groups()
        key = (t, s or t, p)
        prefix = gloss[last:m.start()].strip()
        relation = next((r for r in RELATIONS if prefix == r), "mention")
        if prefix.endswith("CL:") or (links and links[-1]["relation"] == "classifier"
                                       and prefix in (",", "、")):
            relation = "classifier"
        links.append({"relation": relation, "target": ids.get(key), "key": list(key),
                      "start": m.start()})
        last = m.end()
    if links:
        facts["links"] = links
    if REFERENCE.fullmatch(gloss):
        facts["redirect"] = links[0]["target"] if len(links) == 1 else None
    return facts


class Source:
    def __init__(self, rows):
        self.rows = {}
        self.ids = {}
        for row in rows:
            key = entry_id(as_entry(row))
            if key in self.rows or row[:3] in self.ids:
                raise ValueError("Non-unique source entry or reading key")
            self.rows[key] = row
            self.ids[row[:3]] = key
        self.vocabulary = vocabulary_for(self.ids)

    @classmethod
    def bundled(cls):
        with (HERE.parent / "cedict_ts.u8").open(encoding="utf-8") as f:
            return cls(read_entries(f))

    def facts(self, key):
        entry = as_entry(self.rows[key])
        facts = {}
        for n, gloss in entry["parts"].items():
            fields = explicit(gloss, self.ids)
            if fields:
                facts[n] = fields
        return facts

    def redirects(self, key):
        """Only follow unqualified references. Stop at any multi-sense target."""
        result = {}
        for n, facts in self.facts(key).items():
            if "redirect" not in facts:
                continue
            target = facts["redirect"]
            path = []
            while True:
                if not target:
                    state = "missing"
                    break
                if target == key or target in path:
                    state = "cycle"
                    break
                path.append(target)
                parts = as_entry(self.rows[target])["parts"]
                lexical = [g for g in parts.values() if fixed(g) != "note"]
                if len(lexical) != 1 or not REFERENCE.fullmatch(lexical[0]):
                    state = "linked"
                    break
                target = explicit(lexical[0], self.ids)["redirect"]
            result[n] = {"path": path, "state": state}
        return result


def audit(source):
    from .enrich import unit_options
    stats = Counter()
    labels, relations, redirects = Counter(), Counter(), Counter()
    for key, row in source.rows.items():
        entry = as_entry(row)
        stats["entries"] += 1
        stats["parts"] += len(entry["parts"])
        parts = [g for g in entry["parts"].values() if not fixed(g)]
        if parts:
            stats["requests"] += 1
            stats["requested_parts"] += len(parts)
            stats["with_unit_options"] += bool(unit_options(row, source.vocabulary))
        else:
            stats["fixed_only"] += 1
        for n, facts in source.facts(key).items():
            stats["parts_with_metadata"] += 1
            labels.update(item["kind"] for item in facts.get("labels", []))
            relations.update(item["relation"] for item in facts.get("links", []))
            stats["pronunciation_notes"] += len(facts.get("pronunciations", []))
            if "redirect" in facts:
                redirects[source.redirects(key)[n]["state"]] += 1
    return dict(source=stats, labels=labels, relations=relations, redirects=redirects)


if __name__ == "__main__":
    print(json.dumps(audit(Source.bundled()), indent=2))

"""Link people mentioned in entries (teachers, students, family) to their own entries.

Usage:
    python scripts/link_refs.py [--dry-run] [--entry ID]...

For every person-valued claim it sets `"ref": "<person id>"` (an id from
data/people.json) when the mentioned person can be identified:
  1. Wikidata: the entry's Wikidata snapshot names the relative/teacher/student
     as an item (P22 father, P1066 student of, P802 student, ...), and that
     item is a person in the registry whose names match the claim. Family
     properties must match the exact relation, never a pool of relatives.
  2. Registry: exactly one registry person has a matching name and an era
     compatible with this entry. Direct family relations also require matching
     Wikidata evidence (in either direction); names and eras do not prove kinship.
     For other family relations, a known direct relation blocks this fallback.
     Teachers, students and other relations also need birth years that allow
     the relation (see years_compatible); unknown years do not block a link.
Anything else is left without `ref` and listed in data/review/refs-unresolved.csv.
Manual decisions: data/review/ref-overrides.json
    {"<entry id>|<field>|<claim value or family name>": "<person id>" | null}
Family-specific decisions take precedence over that legacy key:
    {"<entry id>|family|<relation>|<name>": "<person id>" | null}
Re-runnable: refs are recomputed every time (overrides win).
--entry may be repeated to regenerate only reviewed entries. --dry-run leaves
entries unchanged; the unresolved review CSV is still written. Scoped runs write
refs-unresolved-selected.csv so the full-corpus review report is preserved.
"""

import argparse
import csv
import json
import re
import sys
from functools import cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import names  # noqa: E402
from publication import blocked_targets  # noqa: E402
from resolve import eras_compatible  # noqa: E402
from sources import wikidata  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = ROOT / "data" / "entries"
PEOPLE = ROOT / "data" / "people.json"
REVIEW = ROOT / "data" / "review"
OVERRIDES = REVIEW / "ref-overrides.json"

# Fields whose claims name a person, and the Wikidata properties that back them.
PERSON_FIELDS = {
    "teachers": ("student_of",),
    "students": ("student",),
    "family": (),
}
# Match complete relation labels. In particular, "אביו החורג", "בן אחיו",
# and compound/uncertain relations must not be treated as a plain father/child.
FAMILY_PROPERTIES = {
    "אביו": "father", "אביה": "father",
    "אמו": "mother", "אמה": "mother",
    "בנו": "child", "בנה": "child", "בניו": "child",
    "בתו": "child", "בתה": "child", "בנותיו": "child",
    "אחיו": "sibling", "אחיה": "sibling",
    "אחותו": "sibling", "אחותה": "sibling",
    "אשתו": "spouse", "רעייתו": "spouse", "בעלה": "spouse",
}
INVERSE_FAMILY_PROPERTIES = {
    "father": ("child",), "mother": ("child",),
    "child": ("father", "mother"),
    "sibling": ("sibling",), "spouse": ("spouse",),
}
# Leading relation words in values like "אביו רבי מימון הדיין" / "בנו רבי אברהם".
RELATION_WORDS = re.compile(
    r"^(אביו|אמו|בנו|בניו|בתו|אחיו|אחותו|חמיו|חותנו|חתנו|גיסו|דודו|נכדו|אשתו|רעייתו|רבו|תלמידו|בן אחיו|בן אחותו)\s+")


# Name matching alone must not link people who cannot have known each other.
# The registry fallback for claims with no relation evidence (teachers,
# students, relations without a Wikidata property) also requires plausible
# years. Direct relations already need Wikidata evidence, so they are trusted.
# Each limit is the (min, max) of the other person's birth year minus this
# person's: a teacher may be up to TEACHER_YOUNGER years younger than a student,
# a parent is older than a child. Descendant/ancestor relations ("מצאצאיו",
# "מזרע ...") span any number of generations.
TEACHER_YOUNGER = 30
YEAR_GAP = {"teachers": (-110, TEACHER_YOUNGER), "students": (-TEACHER_YOUNGER, 110)}
PARENT, CHILD = (-110, -12), (12, 110)
# Keyed by the relation's first words, so "בנו וממלא מקומו" is checked as "בנו".
FAMILY_YEAR_GAP = {
    **{relation: (-110, 110) for relation in FAMILY_PROPERTIES},
    "אביו": PARENT, "אביה": PARENT, "אמו": PARENT, "אמה": PARENT,
    "בנו": CHILD, "בנה": CHILD, "בניו": CHILD, "בתו": CHILD, "בתה": CHILD, "בנותיו": CHILD,
    "חמיו": (-110, 110), "חותנו": (-110, 110), "חתנו": (-110, 110), "גיסו": (-110, 110),
    "דודו": (-110, 110), "בן אחיו": (-110, 110), "בן אחותו": (-110, 110),
    "סבו": (-150, -24), "נכדו": (24, 150),
}
LEADING_RELATION = re.compile(
    "^(" + "|".join(sorted(map(re.escape, FAMILY_YEAR_GAP), key=len, reverse=True)) + r")(?:[\s,]|$)")
LINEAGE_RELATION = re.compile(r"צאצא|מזרע")
# Wikidata stores an imprecise date as one year: "+0300" with century
# precision is the 3rd century. Widen such a year to every year it may mean.
PRECISION_SPAN = {6: 1000, 7: 100, 8: 10}
# A missing birth year is estimated from the death year.
AGE_AT_DEATH = (35, 95)
MAX_LIFESPAN = 120


def _year_range(year, dates):
    """Every year the registry year or the most precise Wikidata values may stand for."""
    values = [v for v in dates or () if v.get("precision", 0) >= 6]
    finest = max((min(v["precision"], 9) for v in values), default=None)
    spans = [(v["year"] - PRECISION_SPAN.get(v["precision"], 0),
              v["year"] + PRECISION_SPAN.get(v["precision"], 0))
             for v in values if min(v["precision"], 9) == finest]
    if year is not None:
        spans.append(next(((lo, hi) for lo, hi in spans if lo <= year <= hi), (year, year)))
    if not spans:
        return None
    return min(lo for lo, _ in spans), max(hi for _, hi in spans)


def birth_range(person, facts=None):
    """(earliest, latest) birth year, or None when the years are unknown or contradictory."""
    facts = facts or {}
    born = _year_range(person.get("born_ce"), facts.get("birth_date"))
    died = _year_range(person.get("died_ce"), facts.get("death_date"))
    if not died:
        return born
    if not born:
        return died[0] - AGE_AT_DEATH[1], died[1] - AGE_AT_DEATH[0]
    lo, hi = max(born[0], died[0] - MAX_LIFESPAN), min(born[1], died[1])
    return (lo, hi) if lo <= hi else None


def year_limit(field, relation=None):
    """(min, max) of the other person's birth year minus this person's, or None when not checked."""
    if field != "family":
        return YEAR_GAP.get(field)
    folded = names.fold(relation or "")
    if not folded or folded in FAMILY_PROPERTIES or LINEAGE_RELATION.search(folded):
        return None
    m = LEADING_RELATION.match(folded)
    return FAMILY_YEAR_GAP[m.group(1)] if m else None


def years_compatible(source, other, field, relation=None, source_facts=None, other_facts=None):
    """False only when no pair of possible birth years fits the relation."""
    limit = year_limit(field, relation)
    if limit is None or "mikra" in (source.get("era"), other.get("era")):
        return True
    a, b = birth_range(source, source_facts), birth_range(other, other_facts)
    if a is None or b is None:
        return True
    return b[0] - a[1] <= limit[1] and b[1] - a[0] >= limit[0]


def mentioned_name(text):
    """The person's name inside a claim value: no relation word, no description."""
    text = re.sub(r"\([^)]*\)", " ", names.fold(text))
    text = RELATION_WORDS.sub("", text.strip())
    text = re.split(r",|\s-\s|;|\sשמילא\s|\sבעל\s", text)[0]
    return text.strip()


def claim_texts(field, claim):
    value = claim["value"]
    if field == "family":
        return value["name"], [value["name"], value["relation"] + " " + value["name"]]
    return value, [value]


def linked_ids(facts, properties):
    return {v["id"] for prop in properties for v in facts.get(prop, []) if "id" in v}


def family_candidate_supported(pid, prop, source_qid, facts, people, facts_for):
    """Do not let the name fallback undo relation-specific Wikidata matching.

    Direct relations need positive evidence. More distant/compound relations
    retain the registry fallback only when no known direct relation contradicts
    it. Ambiguous cases can be resolved explicitly with a scoped override.
    """
    qid = people[pid]["links"].get("wikidata")
    forward = {p for p in INVERSE_FAMILY_PROPERTIES if qid in linked_ids(facts, (p,))}
    if prop in forward:
        return True
    if forward:
        return False
    # An inverse child fact proves parenthood, not whether this is the father
    # or mother. It must not override a different explicitly identified parent.
    if prop in ("father", "mother") and linked_ids(facts, (prop,)):
        return False
    candidate_facts = facts_for(pid) if source_qid and qid else {}
    inverse = {p for p in INVERSE_FAMILY_PROPERTIES
               if source_qid in linked_ids(candidate_facts, (p,))}
    if prop:
        return bool(inverse.intersection(INVERSE_FAMILY_PROPERTIES[prop]))
    return not inverse


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--entry", action="append", metavar="ID", help="only process this entry (repeatable)")
    args = ap.parse_args(argv)

    paths = sorted(ENTRIES.glob("*.json"))
    people = json.loads(PEOPLE.read_text(encoding="utf-8"))
    blocked = blocked_targets(people, (p.stem for p in paths))
    if args.entry:
        requested = set(args.entry)
        missing = requested - {p.stem for p in paths}
        if missing:
            ap.error("unknown entry IDs: " + ", ".join(sorted(missing)))
        paths = [p for p in paths if p.stem in requested]

    by_qid = {p["links"]["wikidata"]: pid for pid, p in people.items() if p["links"].get("wikidata")}
    by_key, by_loose = {}, {}
    for pid, p in people.items():
        for k in names.keys(p["names"]):
            by_key.setdefault(k, set()).add(pid)
        for k in names.loose_keys(p["names"]):
            by_loose.setdefault(k, set()).add(pid)
    overrides = json.loads(OVERRIDES.read_text(encoding="utf-8")) if OVERRIDES.exists() else {}

    @cache
    def facts_for(pid):
        raw = wikidata.load(pid)
        return wikidata.facts(raw)["facts"] if raw else {}

    def registry_years_compatible(eid, pid, field, claim):
        source, other = people.get(eid, {}), people[pid]
        qids = (source.get("links", {}).get("wikidata"), other["links"].get("wikidata"))
        return years_compatible(source, other, field, claim["value"]["relation"] if field == "family" else None,
                                *(facts_for(q) if q else {} for q in qids))

    unresolved, stats = [], {"wikidata": 0, "registry": 0, "override": 0, "unresolved": 0}
    for path in paths:
        entry = json.loads(path.read_text(encoding="utf-8"))
        eid, era = entry["id"], entry["era"]["value"]
        wd_id = entry["sources"].get("wikidata", {}).get("id")
        facts = facts_for(eid) if wd_id else {}
        changed = False
        for field, props in PERSON_FIELDS.items():
            for claim in entry["fields"][field]:
                display, texts = claim_texts(field, claim)
                override_keys = [f"{eid}|{field}|{display}"]
                family_prop = None
                claim_props = props
                if field == "family":
                    relation = claim["value"]["relation"]
                    override_keys.insert(0, f"{eid}|family|{relation}|{display}")
                    family_prop = FAMILY_PROPERTIES.get(names.fold(relation))
                    claim_props = (family_prop,) if family_prop else ()
                override_key = next((k for k in override_keys if k in overrides), None)
                linked_qids = linked_ids(facts, claim_props)
                key_set = names.keys([mentioned_name(t) for t in texts])
                ref, how = None, None
                if override_key is not None:
                    ref, how = overrides[override_key], "override"
                else:
                    wd_hits = {by_qid[q] for q in linked_qids if q in by_qid and by_qid[q] != eid
                               and key_set & names.keys(people[by_qid[q]]["names"])}
                    if len(wd_hits) == 1:
                        ref, how = wd_hits.pop(), "wikidata"
                    else:
                        def candidates(index, keys):
                            return {pid for k in keys for pid in index.get(k, ())
                                    if pid != eid and eras_compatible(people[pid]["era"], era)}

                        def supported(hits):
                            if field != "family":
                                return hits
                            return {pid for pid in hits if family_candidate_supported(
                                pid, family_prop, wd_id, facts, people, facts_for)}

                        name_hits = candidates(by_key, key_set)
                        reg_hits = supported(name_hits)
                        # An unmodelled relation cannot distinguish a known
                        # relative from a same-named stranger. Do not invent
                        # uniqueness by discarding that relative.
                        blocked_family = field == "family" and family_prop is None and reg_hits != name_hits
                        if not reg_hits and not blocked_family:  # spelling variants, e.g. trailing "מפוניבז'"
                            loose = names.loose_keys([mentioned_name(t) for t in texts])
                            loose_hits = candidates(by_loose, loose)
                            name_hits |= loose_hits
                            reg_hits = supported(loose_hits)
                            blocked_family = (field == "family" and family_prop is None
                                              and reg_hits != loose_hits)
                        # Era filtering must not break a tie between explicitly
                        # linked, same-named relatives.
                        if (len(reg_hits) == 1 and not blocked_family
                                and not (field == "family" and len(wd_hits) > 1)
                                and registry_years_compatible(eid, next(iter(reg_hits)), field, claim)):
                            ref, how = reg_hits.pop(), "registry"
                        else:
                            unresolved.append([eid, field, display, mentioned_name(texts[0]),
                                               " | ".join(f"{p}: {people[p]['name']} ({people[p]['era']})"
                                                          for p in sorted(name_hits | wd_hits)[:6])])
                # Resolve against the full registry first, so an excluded namesake
                # cannot cause a link to be reassigned to a different person.
                if ref in blocked:
                    ref = None
                if ref and how:
                    stats[how] += 1
                else:
                    stats["unresolved"] += 1
                if claim.get("ref") != ref:
                    changed = True
                    if ref:
                        claim["ref"] = ref
                    else:
                        claim.pop("ref", None)
        if changed and not args.dry_run:
            path.write_text(json.dumps(entry, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    REVIEW.mkdir(parents=True, exist_ok=True)
    report_name = "refs-unresolved-selected.csv" if args.entry else "refs-unresolved.csv"
    with open(REVIEW / report_name, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["entry", "field", "value", "name_used", "candidates"])
        w.writerows(unresolved)
    print(f"refs: {stats}; unresolved -> data/review/{report_name}")


if __name__ == "__main__":
    main()

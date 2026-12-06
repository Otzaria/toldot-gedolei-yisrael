"""Editorial selection shared by Otzaria's writing and publishing tools."""

import json
from pathlib import Path

SELECTION = Path(__file__).resolve().parents[1] / "config" / "publication-exclusions.json"
EXCLUSIONS = json.loads(SELECTION.read_text(encoding="utf-8"))


# Sources whose historical intake already has a scope policy. Other adapters
# may enrich a linked identity immediately, but new identities need a decision.
HISTORICAL_ORIGINS = {"wikidata", "toldot_tannaim", "seder_hadorot_segron"}
MODERN_ERAS = {"acharonim", "acharonei_zmanenu"}
NEW_CANDIDATE = "new candidate: editorial review"


def is_publishable(pid, people):
    return pid not in EXCLUSIONS and people.get(pid, {}).get("scope") == "ok"


def blocked_targets(people, entry_ids):
    """Apply holds to cards present in this input, preserving older references to unwritten people."""
    return EXCLUSIONS.keys() | {pid for pid in entry_ids if not is_publishable(pid, people)}


def remove_excluded_refs(node, blocked=EXCLUSIONS):
    """Retain historical names and provenance, removing links to unpublished cards."""
    if isinstance(node, dict):
        if node.get("ref") in blocked:
            del node["ref"]
        for value in node.values():
            remove_excluded_refs(value, blocked)
    elif isinstance(node, list):
        for item in node:
            remove_excluded_refs(item, blocked)

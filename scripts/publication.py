"""Editorial selection shared by Otzaria's writing and publishing tools."""

import json
from pathlib import Path

SELECTION = Path(__file__).resolve().parents[1] / "config" / "publication-exclusions.json"
EXCLUSIONS = json.loads(SELECTION.read_text(encoding="utf-8"))


def remove_excluded_refs(node):
    """Retain historical names and provenance, removing links to unpublished cards."""
    if isinstance(node, dict):
        if node.get("ref") in EXCLUSIONS:
            del node["ref"]
        for value in node.values():
            remove_excluded_refs(value)
    elif isinstance(node, list):
        for item in node:
            remove_excluded_refs(item)

"""An upstream card or relationship can return when the fork is refreshed."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import build_site
from app_bundle import build_app_bundle
from publication import EXCLUSIONS, remove_excluded_refs


class PublicationTests(unittest.TestCase):
    def test_upstream_entries_cannot_reintroduce_excluded_cards_or_refs(self):
        with tempfile.TemporaryDirectory() as folder:
            entries = Path(folder)
            # Start from an ordinary, fully populated card. Only its ID and links change.
            source = build_site.ENTRIES / "Q2590159.json"
            original = json.loads(source.read_text(encoding="utf-8"))
            blocked = next(iter(EXCLUSIONS))
            original["id"] = blocked
            (entries / f"{blocked}.json").write_text(json.dumps(original), encoding="utf-8")
            original["id"] = "Q2590159"
            teacher = original["fields"]["teachers"][0]
            teacher["ref"] = blocked
            (entries / "Q2590159.json").write_text(json.dumps(original), encoding="utf-8")
            with patch.object(build_site, "ENTRIES", entries):
                full = build_site.build_bundle()["entries"]
                compact = build_app_bundle()["entries"]
        self.assertEqual([entry["id"] for entry in full], ["Q2590159"])
        self.assertEqual([entry["id"] for entry in compact], ["Q2590159"])
        self.assertEqual(full[0]["fields"]["teachers"][0], {k: v for k, v in teacher.items() if k != "ref"})
        self.assertEqual(compact[0]["teachers"][0], {"name": teacher["value"]})

    def test_reported_cards_do_not_reappear_in_the_app_catalogue(self):
        # These three published cards were visible in the developer build after v0.4.1.
        reported_ids = {"Q330110", "Q2904001", "Q6956233"}
        entries = build_app_bundle()["entries"]
        published_ids = {entry["id"] for entry in entries}
        self.assertTrue(reported_ids <= EXCLUSIONS.keys())
        self.assertFalse(EXCLUSIONS.keys() & published_ids)
        self.assertIn("Q26456", published_ids)  # Rashi remains a navigable card.
        refs = {
            person.get("ref")
            for entry in entries
            for field in ("teachers", "students", "family")
            for person in entry.get(field, [])
        }
        self.assertFalse(EXCLUSIONS.keys() & refs)

    def test_unrelated_and_nested_references(self):
        blocked = next(iter(EXCLUSIONS))
        claim = {"ref": "Q2590159", "alt": [{"value": blocked, "ref": blocked}]}
        remove_excluded_refs(claim)
        self.assertEqual(claim, {"ref": "Q2590159", "alt": [{"value": blocked}]})

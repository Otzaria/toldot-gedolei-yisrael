"""Keep the family correction for R. Yaakov Yisrael Posen in app releases."""

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import app_bundle
import link_refs
import validate


class PosenBiographyTest(unittest.TestCase):
    def setUp(self):
        self.path = ROOT / "data/entries/Q124715492.json"
        self.entry = json.loads(self.path.read_text(encoding="utf-8"))
        self.card = app_bundle.compact(self.entry)

    def test_corrected_burial_is_the_only_place_shown(self):
        self.assertEqual(self.card["buried"], "בית החיים של נציבי ישיבת פוניבז'")
        self.assertEqual(self.entry["fields"]["buried"]["src"], ["app_report"])
        self.assertNotIn("alt", self.entry["fields"]["buried"])

    def test_three_teachers_are_added_without_removing_the_existing_teacher(self):
        self.assertEqual(
            [person["name"] for person in self.card["teachers"]],
            ["רבי נתן שולמן", "רבי אליעזר פוזן", "רבי חיים גריינמן", "רבי נסים קרליץ"],
        )
        self.assertEqual(self.card["teachers"][0]["ref"], "Q27990411")
        for claim in self.entry["fields"]["teachers"][1:]:
            self.assertIn("app_report", claim["src"])

    def test_three_students_are_added_without_removing_the_existing_student(self):
        self.assertEqual(
            [person["name"] for person in self.card["students"]],
            ["רבי יהושע ענבל", "רבי נחום גוטנטג", "רבי אברהם אטיאס", "רבי שלמה זלמן גרוסמן"],
        )
        for claim in self.entry["fields"]["students"][1:]:
            self.assertEqual(claim["src"], ["app_report"])

    def test_family_and_previous_claim_provenance_remain_unchanged(self):
        self.assertEqual(
            self.card["family"],
            [
                {"relation": "אביו", "name": "רבי אליעזר פוזן, דיין"},
                {"relation": "בנו", "name": "רבי ראובן פוזן, ממלא מקומו ברבנות זכרון יעקב"},
                {"relation": "בנו", "name": 'רבי אליהו פוזן, אב"ד בבית דין צדק בני ברק'},
            ],
        )
        self.assertEqual(self.entry["fields"]["teachers"][0]["src"], ["wikidata"])
        self.assertEqual(self.entry["fields"]["students"][0]["src"], ["wikidata"])

    def test_report_is_traceable_in_the_full_and_compact_bundles(self):
        self.assertIn("app_report", self.entry["sources"])
        source = self.entry["sources"]["app_report"]
        raw_bytes = (ROOT / source["raw"]).read_bytes()
        self.assertEqual(hashlib.sha256(raw_bytes).hexdigest(), source["sha256"])
        raw = json.loads(raw_bytes)
        self.assertEqual(raw["number"], 4922)
        self.assertEqual(source["url"], raw["html_url"])
        self.assertEqual(source["updated"], raw["updated_at"])
        self.assertIn("תיקון מנכדי הרב", raw["body"])
        self.assertIn(
            {"credit": "app_report", "title": source["title"], "url": source["url"]},
            self.card["sources"],
        )
        bundle = app_bundle.build_app_bundle("test-4922")
        self.assertIn("app_report", bundle["credits"])
        self.assertEqual(
            next(card for card in bundle["entries"] if card["id"] == self.entry["id"]),
            self.card,
        )

    def test_corrected_entry_passes_schema_and_provenance_validation(self):
        errors, warnings = validate.validate(self.path)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_reference_rebuild_keeps_only_identified_targets(self):
        self.assertEqual(len(self.entry["fields"]["teachers"]), 4)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            path = directory / self.path.name
            path.write_text(json.dumps(self.entry, ensure_ascii=False), encoding="utf-8")
            with (
                patch.object(link_refs, "ENTRIES", directory),
                patch.object(link_refs, "REVIEW", directory / "review"),
                patch.object(sys, "argv", ["link_refs.py"]),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                link_refs.main()
                once = json.loads(path.read_text(encoding="utf-8"))
                link_refs.main()
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), once)
        self.assertEqual(once, self.entry)
        linked = {
            claim["value"]: claim["ref"]
            for field in ("teachers", "students")
            for claim in once["fields"][field]
            if "ref" in claim
        }
        self.assertEqual(linked, {"רבי נתן שולמן": "Q27990411", "רבי נסים קרליץ": "Q2903929"})


if __name__ == "__main__":
    unittest.main()

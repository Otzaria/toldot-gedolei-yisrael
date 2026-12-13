"""Keep the polemic note on R. Avraham Abulafia's card in app releases."""

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import app_bundle


class AbulafiaBiographyTest(unittest.TestCase):
    def setUp(self):
        self.entry = json.loads((ROOT / "data/entries/Q323448.json").read_text(encoding="utf-8"))
        self.card = app_bundle.compact(self.entry)

    def test_summary_ends_with_the_library_wording(self):
        summary = self.card["summary"]
        self.assertTrue(summary.startswith("רב ומקובל מחכמי ספרד"))
        self.assertTrue(summary.endswith("הביאו הרבה מדבריו.]"))
        for phrase in ('רבנו הרשב"א נלחם כנגדו בתוקף רב', "שו\"ת ח\"א סי' תקמ\"ח", "מערכת ספרים"):
            self.assertIn(phrase, summary)
        self.assertEqual(self.entry["fields"]["summary"]["src"], ["wikipedia", "app_report"])

    def test_report_is_traceable(self):
        source = self.entry["sources"]["app_report"]
        raw_bytes = (ROOT / source["raw"]).read_bytes()
        self.assertEqual(hashlib.sha256(raw_bytes).hexdigest(), source["sha256"])
        raw = json.loads(raw_bytes)
        self.assertEqual(raw["number"], 7158)
        self.assertEqual(source["url"], raw["html_url"])
        self.assertEqual(source["updated"], raw["updated_at"])
        self.assertIn(
            {"credit": "app_report", "title": source["title"], "url": source["url"]},
            self.card["sources"],
        )


if __name__ == "__main__":
    unittest.main()

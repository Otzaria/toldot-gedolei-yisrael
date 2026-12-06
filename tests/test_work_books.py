import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import validate


class WorkBooksValidationTest(unittest.TestCase):
    def test_only_accepts_distinct_titles_in_a_list(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "config"
            config.mkdir()
            entry = {"fields": {"works": [{"value": {"title": "Work"}}]}}
            (root / "Q1.json").write_text(json.dumps(entry), encoding="utf-8")
            mappings = config / "work_books.json"
            with patch.object(validate, "ROOT", root), patch.object(validate, "ENTRIES", root):
                for books in ("Book", {"Book": True}, [[]], [], [None], [" Book"], ["A", "A"], ["A", "B"]):
                    with self.subTest(books=books):
                        mappings.write_text(json.dumps({"works": {"Q1": {"Work": books}}}), encoding="utf-8")
                        self.assertEqual(bool(validate.validate_work_books()), books != ["A", "B"])

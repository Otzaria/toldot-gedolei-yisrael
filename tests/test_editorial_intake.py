"""Exercise editorial decisions through the same offline commands used by writers."""

import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import resolve

NEW = "Q900000001"
OTHER_SOURCE = "Q900000002"
UNREGISTERED = "Q900000003"
EXISTING = "Q18530183"
EXCLUDED = "Q76999"
ERA = "acharonei_zmanenu"


class EditorialIntakeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for folder in ("scripts", "config", "schema", "docs"):
            shutil.copytree(ROOT / folder, self.root / folder)
        for folder in ("data/entries", "data/review", "data/raw/wikidata", "data/raw/seder_hadorot_segron"):
            (self.root / folder).mkdir(parents=True)
        self.write("config/sources.json", {"wikidata": {"enabled": True}})
        self.write("config/candidates-extra.json", {"entries": []})
        self.write("config/work_books.json", {"works": {}})
        self.write("data/raw/seder_hadorot_segron/f_01825.html", "")
        for name in ("LICENSE", "NOTICE", "CREDITS.md"):
            shutil.copyfile(ROOT / name, self.root / name)

    def write(self, path, value):
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        (self.root / path).write_text(text, encoding="utf-8")

    def read(self, path):
        return json.loads((self.root / path).read_text(encoding="utf-8"))

    def command(self, script, *args, success=True):
        result = subprocess.run(
            [sys.executable, str(self.root / "scripts" / script), *args], cwd=self.root,
            text=True, encoding="utf-8", capture_output=True,
        )
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout

    def claim(self):
        return json.loads(self.command("queue.py", "claim", "--size", "10"))["ids"]

    def source_card(self):
        entry = json.loads((ROOT / "data/entries" / f"{EXISTING}.json").read_text(encoding="utf-8"))
        for src in entry["sources"].values():
            raw = src["raw"]
            (self.root / raw).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / raw, self.root / raw)
        return entry

    def test_new_source_and_new_modern_identity_wait_for_an_individual_decision(self):
        draft = self.source_card()
        title = draft["fields"]["name"]["value"]
        self.write("config/candidates-full.json", {"entries": [{"id": NEW, "title": title, "era": ERA}]})
        self.write("data/index.json", {NEW: {"title": title, "era": ERA, "links": {}}})
        self.write("data/raw/wikidata/_names.json", {NEW: [title]})
        self.write("data/raw/wikidata/_scope.json", {NEW: {"religion": [], "description": "ראש ישיבה"}})

        # An existing provider offers a new identity with an apparently positive label.
        # The next resolution pass must not silently turn an unresolved case into an approval.
        for _ in range(2):
            self.command("resolve.py")
            self.command("scope.py")
            self.assertEqual(self.read("data/people.json")[NEW]["scope"], "review")
            self.assertEqual(self.claim(), [])

        # A newly integrated provider contributes a different identity with the same name.
        registry = self.read("data/people.json")
        # Older runs used this reason when they sent an identity to the editor.
        registry[NEW]["scope_reason"] = "no Orthodox signal"
        registry[OTHER_SOURCE] = dict(
            registry[NEW], id=OTHER_SOURCE, origin="new_dictionary", origin_key="new_dictionary:1",
            source_keys=["new_dictionary:1"], links={},
        )
        registry[OTHER_SOURCE].pop("scope", None)
        registry[OTHER_SOURCE].pop("scope_reason", None)
        self.write("data/people.json", registry)
        self.write("data/index.json", {pid: {"title": title, "era": ERA, "links": {}} for pid in registry})
        self.command("scope.py")
        self.assertEqual({p["scope"] for p in self.read("data/people.json").values()}, {"review"})
        self.assertEqual(self.claim(), [])
        self.write("data/review/scope-overrides.json", {
            NEW: "ok",
            OTHER_SOURCE: {"status": "review", "reason": "יש לברר אם אלה שני אנשים", "source": "registry:1"},
        })
        self.command("scope.py")
        self.assertEqual(self.read("data/people.json")[OTHER_SOURCE]["scope"], "review")
        with (self.root / "data/review/scope-review.csv").open(encoding="utf-8-sig", newline="") as f:
            self.assertIn(OTHER_SOURCE, {row[0] for row in csv.reader(f) if row})
        self.assertEqual(self.claim(), [NEW])
        brief = (self.root / "data/briefs" / f"{NEW}.md").read_text(encoding="utf-8")
        self.assertIn("https://github.com/Otzaria/toldot-gedolei-yisrael/blob/main/docs/editorial-policy.md", brief)
        self.assertIn("docs/style-guide.md", brief)
        self.assertRegex(brief.lower(), r"uncertain|in doubt")
        self.assertIn("cite the source for each fact", brief.lower())
        self.assertIn("factual wording", brief.lower())
        draft["id"] = NEW
        self.write("new-draft.json", draft)
        self.command("save_entry.py", "new-draft.json")
        self.command("validate.py", NEW)
        self.command("package_release.py", "test", "--out", "built")
        cards = self.read("built/biographies.json")["entries"]
        self.assertEqual([card["id"] for card in cards], [NEW])
        self.assertEqual(cards[0]["fields"]["name"]["value"], title)

        # A later source description can describe someone else in the same sentence.
        # Resolving the next import must retain a recorded decision about this individual.
        self.write("data/raw/wikidata/_scope.json", {
            NEW: {"religion": [], "description": "ראש ישיבה, כתב מכתב לרב רפורמי"},
        })
        self.write("data/index.json", {NEW: {"title": title, "era": ERA, "links": {}}})
        self.command("resolve.py")
        self.command("scope.py")
        self.assertEqual(self.read("data/people.json")[NEW]["scope"], "ok")

    def test_save_validation_and_bundle_share_admission_and_keep_historical_text(self):
        self.write("data/people.json", {
            EXISTING: {"scope": "ok"}, NEW: {"scope": "review"}, EXCLUDED: {"scope": "ok"},
        })
        index = {pid: {"era": ERA} for pid in (EXISTING, NEW, EXCLUDED, UNREGISTERED)}
        self.write("data/index.json", index)
        entry = self.source_card()

        # A historical mention is meaningful text on an otherwise admitted card.
        mention = "השתתף באספה שבה נכח גם שלמה קרליבך."
        entry["fields"]["summary"]["value"] = mention
        teacher = entry["fields"]["teachers"][0]
        teacher["ref"] = NEW
        teacher_name = teacher["value"]
        entry["review"]["flags"].append("במקור מופיע הניסוח: לפי המחקר")
        self.write("draft.json", entry)
        self.command("save_entry.py", "draft.json")
        self.assertNotIn("academic/secular phrase: 'לפי המחקר'", self.command("validate.py", EXISTING))
        entry["fields"]["summary"]["value"] = "לפי המחקר " + mention
        self.write("draft.json", entry)
        self.assertIn("academic/secular phrase: 'לפי המחקר'", self.command("save_entry.py", "draft.json"))
        entry["fields"]["summary"]["value"] = mention
        self.write("draft.json", entry)
        self.command("save_entry.py", "draft.json")
        for pid in (NEW, EXCLUDED, UNREGISTERED):
            entry["id"] = pid
            self.write("draft.json", entry)
            self.command("save_entry.py", "draft.json", success=False)
            target = f"data/entries/{pid}.json"
            self.assertFalse((self.root / target).exists())
            # Model a raw upstream import that bypasses the normal save command.
            self.write(target, entry)
            self.command("validate.py", pid, success=False)
        self.command("validate.py", EXISTING, success=False)
        self.command("package_release.py", "test-release", "--out", "built")
        cards = self.read("built/biographies.json")["entries"]
        self.assertEqual([e["id"] for e in cards], [EXISTING])
        self.assertEqual(cards[0]["fields"]["summary"]["value"], mention)
        published_teacher = cards[0]["fields"]["teachers"][0]
        self.assertEqual(published_teacher["value"], teacher_name)
        self.assertNotIn("ref", published_teacher)

    def test_source_alias_of_excluded_person_and_confirmed_namesake(self):
        def proposal(pid, key, name, aliases, wikidata=None):
            return {
                "id": pid, "key": key, "source": key.split(":")[0], "name": name, "aliases": aliases,
                "era": ERA, "born_ce": None, "died_ce": None, "links": {"wikidata": wikidata} if wikidata else {},
            }

        retained = "Q7499572"
        shared_name = "כינוי זהה"
        catalog = [
            proposal(EXCLUDED, "wikidata:" + EXCLUDED, "שם אחד", [shared_name], EXCLUDED),
            proposal(retained, "wikidata:" + retained, "שם שני", [shared_name, "כינוי ייחודי"], retained),
        ]
        exact = proposal("import-1", "new_source:exact", "איות אחר", [], EXCLUDED)
        uncertain = proposal("import-2", "new_source:uncertain", "שם שני", [shared_name])
        only_name = proposal("import-5", "new_source:only_name", "כינוי ייחודי", [])
        confirmed = proposal("import-3", "new_source:confirmed", "כינוי ייחודי", [])
        different = proposal("import-4", "new_source:different", "שם שני", [shared_name])
        self.write("config/sources.json", {"wikidata": {"enabled": True}, "toldot_tannaim": {"enabled": True}})
        self.write("data/review/overrides.json", {confirmed["key"]: retained, different["key"]: "new"})

        # Feed proposals through an existing adapter slot. All identity resolution,
        # override handling and file generation below are the normal implementations.
        for first, second in ((uncertain, exact), (exact, uncertain)):
            with self.subTest(first=first["key"]):
                self.write("data/people.json", {})
                with patch.multiple(
                    resolve, ROOT=self.root, PEOPLE=self.root / "data/people.json",
                    REVIEW=self.root / "data/review", OVERRIDES=self.root / "data/review/overrides.json",
                    wikidata_proposals=lambda: catalog,
                    toldot_proposals=lambda: [first, second, only_name, confirmed, different],
                    seder_proposals=lambda: [],
                ):
                    resolve.main()
                people = self.read("data/people.json")
                self.assertEqual(set(people), {EXCLUDED, retained, different["id"]})
                self.assertIn(exact["key"], people[EXCLUDED]["source_keys"])
                self.assertIn(confirmed["key"], people[retained]["source_keys"])
                self.assertEqual(people[different["id"]]["scope"], "review")
                with (self.root / "data/review/resolve-ambiguous.csv").open(encoding="utf-8-sig", newline="") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual([row["source_key"] for row in rows], [uncertain["key"], only_name["key"]])
                self.assertIn(EXCLUDED, rows[0]["candidates"])
                self.assertIn(retained, rows[1]["candidates"])

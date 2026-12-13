"""Regression: name matching alone must not link people whose years make acquaintance impossible
(Otzaria/otzaria#3449, #4843: same-name people from different centuries), and imprecise
Wikidata years must not unlink people who did know each other."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import link_refs


def person(born=None, died=None, era=None):
    return {"born_ce": born, "died_ce": died, "era": era}


def dates(year, precision):
    return [{"year": year, "precision": precision}]


class YearsCompatibleTests(unittest.TestCase):
    def test_impossible_teacher_gap_is_rejected(self):
        self.assertFalse(link_refs.years_compatible(person(1859, 1934), person(1530, 1608), "teachers"))

    def test_plausible_teacher_gap_is_kept(self):
        self.assertTrue(link_refs.years_compatible(person(1760, 1830), person(1700, 1770), "teachers"))
        self.assertTrue(link_refs.years_compatible(person(1700, 1770), person(1760, 1830), "students"))

    def test_teacher_far_younger_than_student_is_rejected(self):
        # Shraga Feivel Mendlowitz (b. 1886) is a namesake of Yaakov David Kalish's teacher (b. 1814).
        self.assertFalse(link_refs.years_compatible(person(1814, 1878), person(1886, 1948), "teachers"))
        self.assertFalse(link_refs.years_compatible(person(1926, 2019), person(1860, 1936), "students"))
        self.assertTrue(link_refs.years_compatible(person(1800, 1870), person(1820, 1890), "teachers"))

    def test_direct_relation_relies_on_wikidata_evidence(self):
        self.assertTrue(link_refs.years_compatible(person(1747, 1827), person(990, 1053), "family", "בנו"))

    def test_compound_direct_relation_is_checked(self):
        self.assertFalse(link_refs.years_compatible(
            person(1747, 1827), person(990, 1053), "family", "בנו וממלא מקומו"))

    def test_relation_without_wikidata_property_is_checked(self):
        self.assertFalse(link_refs.years_compatible(person(1906, 2000), person(1793, 1876), "family", "חתנו"))
        self.assertFalse(link_refs.years_compatible(person(1819, 1879), person(1200, 1275), "family", "סבו מצד אמו"))
        self.assertTrue(link_refs.years_compatible(person(1015, 1105), person(1150, 1230), "family", "נכדו"))

    def test_parents_and_grandparents_are_older(self):
        self.assertFalse(link_refs.years_compatible(
            person(1920, 1993), person(1878, 1936), "family", "בנו וממלא מקומו"))
        self.assertTrue(link_refs.years_compatible(
            person(1878, 1936), person(1920, 1993), "family", "בנו וממלא מקומו"))
        self.assertFalse(link_refs.years_compatible(person(1808, 1882), person(1730, 1797), "family", "נכדו"))
        self.assertFalse(link_refs.years_compatible(person(1906, 2003), person(1929, 2020), "family", "סבו"))
        self.assertTrue(link_refs.years_compatible(person(1906, 2003), person(1840, 1910), "family", "סבו"))

    def test_relation_word_followed_by_a_comma_is_checked(self):
        self.assertFalse(link_refs.years_compatible(
            person(1819, 1879), person(1200, 1275), "family", "נכדו, בן בתו"))

    def test_descendant_relation_is_never_checked(self):
        self.assertTrue(link_refs.years_compatible(person(1160, 1230), person(1685, 1741), "family", "מצאצאיו"))

    def test_unmodelled_relation_is_not_checked(self):
        self.assertTrue(link_refs.years_compatible(person(1850, 1920), person(1000, 1070), "family", "קרוב משפחתו"))

    def test_missing_years_do_not_block(self):
        self.assertTrue(link_refs.years_compatible(person(), person(1530, 1608), "teachers"))
        self.assertTrue(link_refs.years_compatible(person(1859, 1934), person(), "teachers"))

    def test_estimated_birth_year_gets_a_margin(self):
        # Born unknown, died 1940 => born 1845-1905; 1845 - 1760 = 85 <= 110.
        self.assertTrue(link_refs.years_compatible(person(None, 1940), person(1760, 1830), "teachers"))
        self.assertFalse(link_refs.years_compatible(person(None, 1940), person(1500, 1570), "teachers"))

    def test_century_precision_covers_the_whole_century(self):
        # Rabbi Yochanan (b. 180) and his teacher Rabbi Yannai, whom Wikidata dates "+0300", century.
        yochanan, yannai = person(180, 279), person(300, 300)
        self.assertFalse(link_refs.years_compatible(yochanan, yannai, "teachers"))
        self.assertTrue(link_refs.years_compatible(
            yochanan, yannai, "teachers", other_facts={"birth_date": dates(300, 7), "death_date": dates(300, 7)}))

    def test_decade_precision_and_years_before_the_common_era(self):
        self.assertFalse(link_refs.years_compatible(person(1700, 1770), person(1820, 1890), "students"))
        self.assertTrue(link_refs.years_compatible(
            person(1700, 1770), person(1820, 1890), "students", other_facts={"birth_date": dates(1820, 8)}))
        self.assertTrue(link_refs.years_compatible(person(-110, -10), person(-10, 70), "students"))
        self.assertFalse(link_refs.years_compatible(person(-300, -230), person(-10, 70), "students"))

    def test_precise_value_outweighs_a_coarse_one(self):
        # David HaNagid II: Wikidata has both 1335 and "+1350", century precision.
        nagid = person(1335, 1414)
        century = {"birth_date": dates(1350, 7)}
        both = {"birth_date": dates(1350, 7) + dates(1335, 9)}
        self.assertTrue(link_refs.years_compatible(person(1174, 1250), nagid, "family", "נכדו", other_facts=century))
        self.assertFalse(link_refs.years_compatible(person(1174, 1250), nagid, "family", "נכדו", other_facts=both))

    def test_contradictory_years_do_not_block(self):
        # Born after death: the registry years cannot be trusted.
        self.assertTrue(link_refs.years_compatible(person(1800, 1791), person(1680, 1756), "students"))
        self.assertTrue(link_refs.years_compatible(person(1000, 1300), person(1500, 1570), "students"))

    def test_biblical_figures_are_not_checked(self):
        self.assertTrue(link_refs.years_compatible(
            person(-2037, -1573, "mikra"), person(-1652, -1505, "mikra"), "students"))


class RegeneratedEntriesTests(unittest.TestCase):
    def refs(self, eid, field):
        entry = json.loads((ROOT / "data" / "entries" / f"{eid}.json").read_text(encoding="utf-8"))
        return {claim.get("ref") for claim in entry["fields"][field]}

    def test_impossible_links_are_gone(self):
        self.assertNotIn("Q2407102", self.refs("Q105047007", "teachers"))
        self.assertNotIn("Q2407102", self.refs("Q105047007", "family"))
        self.assertNotIn("Q6639878", self.refs("Q472619", "teachers"))
        self.assertNotIn("Q2903825", self.refs("Q11715126", "teachers"))  # teacher born 72 years later
        self.assertNotIn("Q426140", self.refs("Q7192509", "family"))  # "grandson" born 78 years earlier
        self.assertNotIn("Q101435248", self.refs("Q85998071", "family"))

    def test_links_with_imprecise_years_are_kept(self):
        self.assertIn("Q2124910", self.refs("Q1397565", "teachers"))  # Rabbi Yochanan - Rabbi Yannai
        self.assertIn("Q743217", self.refs("Q742620", "students"))  # Rav Ashi - Ravina

    def test_reviewed_links_are_kept(self):
        self.assertIn("Q319062", self.refs("Q55649549", "teachers"))  # older disciple of the Baal Shem Tov
        self.assertIn("Q2778204", self.refs("Q11715126", "family"))
        self.assertIn("Q6988062", self.refs("Q2895441", "family"))  # the Spinka son, not a namesake
        self.assertIn("Q18121715", self.refs("Q13811467", "teachers"))  # Shraga Feivel of Gritza


if __name__ == "__main__":
    unittest.main()

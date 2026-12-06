"""Regression: name matching alone must not link people whose years make acquaintance impossible
(Otzaria/otzaria#3449, #4843: same-name people from different centuries)."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import link_refs


def person(born=None, died=None):
    return {"born_ce": born, "died_ce": died}


class YearsCompatibleTests(unittest.TestCase):
    def test_impossible_teacher_gap_is_rejected(self):
        self.assertFalse(link_refs.years_compatible(person(1859, 1934), person(1530, 1608), "teachers"))

    def test_plausible_teacher_gap_is_kept(self):
        self.assertTrue(link_refs.years_compatible(person(1760, 1830), person(1700, 1770), "students"))

    def test_direct_relation_gap_is_rejected(self):
        self.assertFalse(link_refs.years_compatible(person(1747, 1827), person(990, 1053), "family", "בנו"))

    def test_descendant_relation_is_never_checked(self):
        self.assertTrue(link_refs.years_compatible(person(1160, 1230), person(1685, 1741), "family", "מצאצאיו"))

    def test_missing_years_do_not_block(self):
        self.assertTrue(link_refs.years_compatible(person(), person(1530, 1608), "teachers"))
        self.assertTrue(link_refs.years_compatible(person(1859, 1934), person(), "teachers"))

    def test_estimated_birth_year_gets_a_margin(self):
        # Born unknown, died 1940 => estimated birth 1875; 1875 - 1760 = 115 <= 110 + 30.
        self.assertTrue(link_refs.years_compatible(person(None, 1940), person(1760, 1830), "teachers"))
        self.assertFalse(link_refs.years_compatible(person(None, 1940), person(1500, 1570), "teachers"))

    def test_unmodelled_relation_is_not_checked(self):
        self.assertTrue(link_refs.years_compatible(person(1850, 1920), person(1000, 1070), "family", "קרוב משפחתו"))


if __name__ == "__main__":
    unittest.main()

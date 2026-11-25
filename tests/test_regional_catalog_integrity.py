"""Every selected edition must resolve consistently from its official number or source."""
import unittest
from packages.application.industry_review import formulas_for
from packages.reference_data import load_validated_catalog


class RegionalEditionTests(unittest.TestCase):
    def test_all_official_sources_and_industry_rules_match_selected_edition(self):
        data=load_validated_catalog()
        sources={s["source_id"]:s for s in data["sources"]}
        self.assertEqual({s["standard_number"].split("—")[0] for s in data["standards"]},
                         {"GB/T 32150", *(f"GB/T 32151.{p}" for p in (1,2,4,5,7,8,10,11,13,15,16,21,22,23,25,27,34,41))})
        for std in data["standards"]:
            with self.subTest(standard=std["standard_number"]):
                source=sources[std["official_source_id"]]
                self.assertEqual(source["document_no"],std["standard_number"])
                self.assertEqual(source["official_url"],std["official_source_url"])
                self.assertEqual(source["effective_from"],std["implementation_date"])
                if std["standard_id"] not in ("gbt_32150_2025","gbt_32151_34_2024"):
                    formulas=formulas_for(std["standard_id"])
                    self.assertTrue(formulas)
                    for formula in formulas:
                        self.assertTrue(formula.title and formula.clause and formula.unit and formula.fields)

    def test_unregistered_editions_do_not_inherit_calculation(self):
        for edition in ("gbt_32151_5_2015","gbt_32151_4_2015","gbt_32151_11_2018","gbt_32151_41_2099"):
            self.assertFalse(formulas_for(edition))

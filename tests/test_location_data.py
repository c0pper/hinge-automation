from __future__ import annotations

import json
import unittest
from pathlib import Path

from hinge_auto import location


DATA_PATH = (
    Path(__file__).resolve().parents[1]
    / "hinge_auto"
    / "data"
    / "campania_places.json"
)


class CampaniaGazetteerDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(DATA_PATH.read_text(encoding="utf-8"))

    def test_all_five_provinces_cover_all_campania_comuni(self):
        comuni = self.data["comuni"]
        self.assertEqual(
            set(comuni),
            {"Avellino", "Benevento", "Caserta", "Napoli", "Salerno"},
        )
        self.assertEqual(set(self.data["provinces"]), set(comuni))
        self.assertEqual(len(comuni["Avellino"]), 118)
        self.assertEqual(len(comuni["Benevento"]), 78)
        self.assertEqual(len(comuni["Caserta"]), 104)
        self.assertEqual(len(comuni["Napoli"]), 92)
        self.assertEqual(len(comuni["Salerno"]), 158)
        self.assertEqual(sum(len(names) for names in comuni.values()), 550)
        for province, names in comuni.items():
            self.assertEqual(len(set(names)), len(names), province)
            self.assertTrue(all(name.strip() for name in names), province)

    def test_representative_small_villages_are_present(self):
        napoli = set(self.data["comuni"]["Napoli"])
        for village in (
            "Somma Vesuviana",
            "Sant'Anastasia",
            "Pollena Trocchia",
        ):
            self.assertIn(village, napoli)

    def test_representative_naples_neighbourhoods_are_present(self):
        neighbourhoods = set(self.data["neighbourhoods"])
        for name in ("Vomero", "Posillipo", "Chiaia", "Fuorigrotta"):
            self.assertIn(name, neighbourhoods)

    def test_aliases_and_categories_are_populated(self):
        self.assertTrue(self.data["frazioni"])
        self.assertIn("Campania", self.data["region_aliases"])
        self.assertEqual(self.data["province_aliases"]["Naples"], "Napoli")
        self.assertEqual(self.data["place_aliases"]["Naples"], "Napoli")
        self.assertEqual(self.data["place_aliases"]["Pompeii"], "Pompei")
        self.assertTrue(self.data["institutions"])
        self.assertTrue(self.data["landmarks"])
        self.assertTrue(self.data["tie_only_cues"])
        self.assertTrue(self.data["outside_places"])

    def test_alias_locality_lookups_resolve(self):
        gazetteer = location.build_gazetteer()
        for value, expected in (
            ("Naples", "campania"),
            ("Naples, Italy", "campania"),
            ("Royal Naples", "campania"),
            ("Royal Naples, Naples", "campania"),
            ("Royal Naples, Napoli", "campania"),
            ("Napoli", "campania"),
            ("Vomero, Napoli", "campania"),
            ("Somma Vesuviana, Italia", "campania"),
            ("Campania", "campania"),
            ("Milan, Italy", "outside"),
            ("Berlin", "outside"),
            ("Naples, Florida", "unknown"),
        ):
            with self.subTest(value=value):
                self.assertEqual(
                    gazetteer.resolve_locality(value).kind, expected
                )

    def test_canonical_place_display_normalizes_aliases(self):
        cases = (
            ("Naples", "Napoli"),
            ("Naples, Italy", "Napoli"),
            ("Royal Naples", "Napoli"),
            ("Royal Naples, Naples", "Napoli"),
            ("Royal Naples, Napoli", "Napoli"),
            ("napoli", "Napoli"),
            ("Napoli, Italy", "Napoli"),
            ("Naples italy", "Napoli"),
            ("Napoli NA", "Napoli"),
            ("Vomero", "Vomero"),
            ("Vomero, Napoli", "Vomero"),
            ("Pompeii", "Pompei"),
            ("Milan, Italy", "Milan, Italy"),
            ("Rome", "Rome"),
            ("Naples, Florida", "Naples, Florida"),
            ("", ""),
        )
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(
                    location.canonical_place_display(value), expected
                )


if __name__ == "__main__":
    unittest.main()

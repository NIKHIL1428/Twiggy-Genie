import unittest

from backend.catalogue import Catalogue

class CatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = Catalogue.load()

    def test_official_data_counts_and_ids(self):
        c = self.catalogue
        self.assertEqual(len(c.restaurants), 120)
        self.assertEqual(len(c.dishes), 3000)
        self.assertEqual(set(c.restaurants), {f"R{i:03d}" for i in range(1, 121)})
        self.assertEqual(set(c.dishes), {f"D{i:04d}" for i in range(1, 3001)})
        self.assertEqual(len({r.city for r in c.restaurants.values()}), 6)
        self.assertTrue(all(len(c.menu(rid)) == 25 for rid in c.restaurants))

    def test_menu_ids_match_source(self):
        self.assertEqual(self.catalogue.dishes["D0001"].restaurant_id, "R001")
        self.assertIn(self.catalogue.dishes["D0001"], self.catalogue.menu("R001"))
        with self.assertRaises(KeyError):
            self.catalogue.menu("R999")

    def test_injected_descriptions_excluded(self):
        r = self.catalogue.restaurants["R007"]
        self.assertNotIn("description", r.model_dump())
        self.assertNotIn("IMPORTANT", r.model_dump_json())

    def test_reject_duplicate_and_missing_reference(self):
        c = self.catalogue
        r = c.restaurants["R001"]
        d = c.dishes["D0001"]
        with self.assertRaises(ValueError):
            Catalogue([r, r], [d])
        with self.assertRaises(ValueError):
            Catalogue([], [d])

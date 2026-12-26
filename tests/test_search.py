import unittest
from backend.catalogue import Catalogue
from backend.constraints import dish_allowed
from backend.eta import distance_km, eta_minutes
from backend.models import Profile
from backend.search import CatalogueService, SearchFilters

class SearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = Catalogue.load()
        cls.service = CatalogueService(cls.catalogue)

    def test_constrained_search(self):
        p = Profile(diet="veg", allergens=["peanuts"], city="Bengaluru", budget=300)
        rows = self.service.search(p, SearchFilters(max_price=400, min_spice=3, max_eta_minutes=30))
        self.assertTrue(rows)
        for row in rows:
            self.assertTrue(row.restaurant.is_open)
            self.assertEqual(row.restaurant.city, p.city)
            for item in row.suggested_dishes:
                self.assertEqual(item.dish.veg_type, "veg")
                self.assertNotIn("peanut", item.dish.allergens)
                self.assertLessEqual(item.dish.price, 300)
                self.assertGreaterEqual(item.dish.spice_level, 3)
                self.assertLessEqual(item.eta_minutes, 30)

    def test_allergen_and_diet_cannot_be_weakened(self):
        p = Profile(diet="jain", allergens=["nuts"], city="Delhi")
        rows = self.service.search(p, SearchFilters(diet="nonveg"))
        self.assertTrue(rows)
        for row in rows:
            for item in row.suggested_dishes:
                self.assertTrue(item.dish.jain_friendly)
                self.assertEqual(item.dish.veg_type, "veg")
                self.assertFalse({"peanut", "tree_nut"} & set(item.dish.allergens))

    def test_unknown_allergen_fails_closed(self):
        p = Profile(diet="veg", allergens=["unlisted allergen"], city="Delhi")
        self.assertEqual(self.service.search(p, SearchFilters()), [])

    def test_menu_matches_profile_and_city(self):
        p = Profile(diet="eggetarian", allergens=["dairy"], city="Bengaluru")
        menu = self.service.menu(p, "R001")
        self.assertTrue(menu.items)
        for item in menu.items:
            self.assertIn(item.dish.veg_type, ("veg", "egg"))
            self.assertNotIn("dairy", item.dish.allergens)
        with self.assertRaises(KeyError):
            self.service.menu(p, "R002")
        with self.assertRaises(KeyError):
            self.service.menu(p, "R999")

    def test_closed_restaurant_excluded(self):
        p = Profile(diet="nonveg", city="Bengaluru")
        results = self.service.search(p, SearchFilters(limit=100))
        self.assertNotIn("R013", [row.restaurant.id for row in results])
        self.assertFalse(self.service.menu(p, "R013").restaurant.is_open)

    def test_eta_includes_prep_plus_distance(self):
        restaurant = self.catalogue.restaurants["R001"]
        dish = self.catalogue.dishes["D0001"]
        same = Profile(diet="veg", city=restaurant.city, lat=restaurant.lat, lng=restaurant.lng)
        farther = same.model_copy(update={"lat": restaurant.lat + 0.1})
        self.assertEqual(distance_km(restaurant.lat, restaurant.lng, restaurant.lat, restaurant.lng), 0)
        self.assertEqual(eta_minutes(restaurant, dish, same), dish.prep_minutes)
        self.assertGreater(eta_minutes(restaurant, dish, farther), dish.prep_minutes)
        self.assertAlmostEqual(distance_km(0, 0, 1, 0), 111.195, places=2)

    def test_sort_and_rating(self):
        p = Profile(diet="nonveg", city="Mumbai")
        rows = self.service.search(p, SearchFilters(min_rating=4, sort_by="price", limit=4))
        self.assertTrue(rows)
        self.assertLessEqual(len(rows), 4)
        self.assertTrue(all(r.restaurant.rating >= 4 for r in rows))
        self.assertEqual([r.min_price for r in rows], sorted(r.min_price for r in rows))

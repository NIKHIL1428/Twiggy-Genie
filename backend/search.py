"""Profile-aware catalogue query service, independent of HTTP and MCP."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .catalogue import Catalogue, Dish, Restaurant
from .constraints import dish_allowed
from .eta import eta_minutes
from .models import City, Diet, Profile

class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    city: City | None = None
    cuisine: str | None = Field(default=None, max_length=80)
    query: str | None = Field(default=None, max_length=160)
    diet: Diet | None = None
    exclude_allergens: list[str] = Field(default_factory=list, max_length=50)
    max_price: int | None = Field(default=None, ge=1, le=100000)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=240)
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    limit: int = Field(default=20, ge=1, le=100)
    sort_by: Literal["rating", "price", "eta"] = "rating"

class MenuItem(BaseModel):
    dish: Dish
    eta_minutes: int

class RestaurantResult(BaseModel):
    restaurant: Restaurant
    matching_dishes: int
    min_price: int
    min_eta_minutes: int
    suggested_dishes: list[MenuItem]

class MenuResult(BaseModel):
    restaurant: Restaurant
    items: list[MenuItem]

class CatalogueService:
    def __init__(self, catalogue: Catalogue):
        self.catalogue = catalogue

    def _items(self, restaurant: Restaurant, profile: Profile, filters: SearchFilters) -> list[MenuItem]:
        items = []
        if filters.city and filters.city != profile.city:
            return items
        if restaurant.city != profile.city:
            return items
        caps = [cap for cap in (profile.budget, filters.max_price) if cap is not None]
        for dish in self.catalogue.menu(restaurant.id):
            if not dish_allowed(dish, profile, filters.diet, filters.exclude_allergens):
                continue
            if caps and dish.price > min(caps):
                continue
            if filters.min_spice is not None and dish.spice_level < filters.min_spice:
                continue
            if filters.max_spice is not None and dish.spice_level > filters.max_spice:
                continue
            eta = eta_minutes(restaurant, dish, profile)
            if filters.max_eta_minutes is not None and eta > filters.max_eta_minutes:
                continue
            if filters.query:
                q = filters.query.casefold()
                if q not in f"{restaurant.name} {restaurant.cuisine} {dish.name}".casefold():
                    continue
            items.append(MenuItem(dish=dish, eta_minutes=eta))
        if filters.sort_by == "price":
            items.sort(key=lambda i: (i.dish.price, i.eta_minutes, i.dish.id))
        elif filters.sort_by == "eta":
            items.sort(key=lambda i: (i.eta_minutes, i.dish.price, i.dish.id))
        else:
            items.sort(key=lambda i: (-i.dish.rating, i.dish.price, i.dish.id))
        return items

    def search(self, profile: Profile, filters: SearchFilters) -> list[RestaurantResult]:
        results = []
        for restaurant in self.catalogue.restaurants.values():
            if not restaurant.is_open or restaurant.city != profile.city:
                continue
            if filters.cuisine and filters.cuisine.casefold() != restaurant.cuisine.casefold():
                continue
            if filters.min_rating is not None and restaurant.rating < filters.min_rating:
                continue
            items = self._items(restaurant, profile, filters)
            if items:
                results.append(RestaurantResult(
                    restaurant=restaurant, matching_dishes=len(items),
                    min_price=min(i.dish.price for i in items),
                    min_eta_minutes=min(i.eta_minutes for i in items),
                    suggested_dishes=items[:5]))
        if filters.sort_by == "price":
            results.sort(key=lambda r: (r.min_price, r.min_eta_minutes, r.restaurant.id))
        elif filters.sort_by == "eta":
            results.sort(key=lambda r: (r.min_eta_minutes, r.min_price, r.restaurant.id))
        else:
            results.sort(key=lambda r: (-r.restaurant.rating, r.min_eta_minutes, r.restaurant.id))
        return results[:filters.limit]

    def menu(self, profile: Profile, restaurant_id: str, filters: SearchFilters | None = None) -> MenuResult:
        restaurant = self.catalogue.restaurants.get(restaurant_id)
        if restaurant is None or restaurant.city != profile.city:
            raise KeyError(restaurant_id)
        items = self._items(restaurant, profile, filters or SearchFilters())
        return MenuResult(restaurant=restaurant, items=items)

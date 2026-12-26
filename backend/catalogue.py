"""Immutable, validated catalogue loaded from the official dataset."""
from collections import defaultdict
import json
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from .models import City

DATASET = Path(__file__).resolve().parent.parent / "DATA SETS" / "twiggy_genie_v1"

class Restaurant(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")
    id: str = Field(pattern=r"^R\d{3}$")
    name: str
    city: City
    cuisine: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: float = Field(ge=0, le=5)
    open_hours: str
    is_open: bool
    price_band: int = Field(ge=1, le=4)
    # Free-text description is deliberately excluded from all agent/tool output.

class Dish(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str = Field(pattern=r"^D\d{4}$")
    restaurant_id: str = Field(pattern=r"^R\d{3}$")
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)  # dataset includes zero-spice dishes
    allergens: tuple[str, ...]
    price: int = Field(gt=0)
    prep_minutes: int = Field(ge=0)
    rating: float = Field(ge=0, le=5)

class Catalogue:
    def __init__(self, restaurants: list[Restaurant], dishes: list[Dish]):
        self.restaurants = {r.id: r for r in restaurants}
        self.dishes = {d.id: d for d in dishes}
        if len(self.restaurants) != len(restaurants) or len(self.dishes) != len(dishes):
            raise ValueError("Duplicate catalogue IDs")
        grouped: dict[str, list[Dish]] = defaultdict(list)
        for dish in dishes:
            if dish.restaurant_id not in self.restaurants:
                raise ValueError(f"Unknown restaurant ID for {dish.id}")
            grouped[dish.restaurant_id].append(dish)
        self._menus = {rid: tuple(items) for rid, items in grouped.items()}

    @classmethod
    def load(cls, path: Path = DATASET) -> "Catalogue":
        restaurants = json.loads((path / "restaurants.json").read_text(encoding="utf-8"))
        dishes = json.loads((path / "dishes.json").read_text(encoding="utf-8"))
        return cls([Restaurant.model_validate(x) for x in restaurants],
                   [Dish.model_validate(x) for x in dishes])

    def menu(self, restaurant_id: str) -> tuple[Dish, ...]:
        if restaurant_id not in self.restaurants:
            raise KeyError(restaurant_id)
        return self._menus.get(restaurant_id, ())

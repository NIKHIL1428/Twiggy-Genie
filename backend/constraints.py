"""Deterministic safety checks reusable for search, carts and checkout."""
from .catalogue import Dish
from .models import Diet, Profile

KNOWN_ALLERGENS = frozenset({"peanut", "tree_nut", "dairy", "egg", "gluten", "soy", "shellfish"})
ALIASES = {
    "peanuts": {"peanut"}, "groundnut": {"peanut"}, "groundnuts": {"peanut"},
    "tree_nuts": {"tree_nut"}, "nuts": {"peanut", "tree_nut"}, "nut": {"peanut", "tree_nut"},
    "milk": {"dairy"}, "milk_protein": {"dairy"}, "eggs": {"egg"},
    "wheat": {"gluten"}, "soya": {"soy"}, "soybean": {"soy"},
    "prawn": {"shellfish"}, "prawns": {"shellfish"}, "shrimp": {"shellfish"},
}

def diet_allows(dish: Dish, diet: Diet) -> bool:
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    if diet == "veg":
        return dish.veg_type == "veg"
    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    return diet == "nonveg"

def allergens_for(values: list[str]) -> tuple[set[str], set[str]]:
    known, unknown = set(), set()
    for value in values:
        name = value.strip().lower().replace(" ", "_").replace("-", "_")
        if name in KNOWN_ALLERGENS:
            known.add(name)
        elif name in ALIASES:
            known.update(ALIASES[name])
        else:
            unknown.add(name)
    return known, unknown

def dish_allowed(dish: Dish, profile: Profile, diet: Diet | None = None,
                 extra_allergens: list[str] | None = None) -> bool:
    if not diet_allows(dish, profile.diet) or (diet is not None and not diet_allows(dish, diet)):
        return False
    allergens, unknown = allergens_for(profile.allergens + (extra_allergens or []))
    # Catalogue cannot guarantee safety for allergens outside its declared vocabulary.
    return not unknown and not (allergens & set(dish.allergens))

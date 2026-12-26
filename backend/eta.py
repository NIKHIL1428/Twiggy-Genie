"""Distance-based ETA shared by catalogue search and commerce."""
import math
from .catalogue import Restaurant, Dish
from .models import Profile

EARTH_RADIUS_KM = 6371.0088
ROAD_DISTANCE_FACTOR = 1.25
DELIVERY_SPEED_KMH = 22.0

def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    a, b = math.radians(lat1), math.radians(lat2)
    dlat, dlng = b - a, math.radians(lng2 - lng1)
    h = math.sin(dlat / 2)**2 + math.cos(a)*math.cos(b)*math.sin(dlng / 2)**2
    return EARTH_RADIUS_KM * 2 * math.asin(math.sqrt(min(1.0, max(0.0, h))))

def travel_minutes(restaurant: Restaurant, profile: Profile) -> int:
    p = profile.with_location()
    km = distance_km(restaurant.lat, restaurant.lng, p.lat, p.lng)
    return math.ceil(km * ROAD_DISTANCE_FACTOR / DELIVERY_SPEED_KMH * 60)

def eta_minutes(restaurant: Restaurant, dish: Dish, profile: Profile) -> int:
    return dish.prep_minutes + travel_minutes(restaurant, profile)

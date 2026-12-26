"""Derive a user's usual dish from completed orders without extra personal-data storage."""
from collections import Counter
from .models import Profile
from .catalogue import Catalogue
from .constraints import dish_allowed

def usual_dishes(orders, profile:Profile, catalogue:Catalogue):
    counts=Counter()
    last={}
    for order in orders:
        if order.status!="DELIVERED":
            continue
        for line in order.snapshot.cart.items:
            dish=catalogue.dishes.get(line.dish.id)
            if dish is None:
                continue
            restaurant=catalogue.restaurants[dish.restaurant_id]
            if restaurant.city!=profile.city or not restaurant.is_open or not dish_allowed(dish,profile):
                continue
            if profile.budget is not None and dish.price>profile.budget:
                continue
            counts[dish.id]+=1
            last[dish.id]=max(last.get(dish.id,0),order.placed_at)
    return [catalogue.dishes[k] for k in sorted(counts,key=lambda k:(-counts[k],-last[k],k))]

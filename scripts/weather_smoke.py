"""Verify live weather recommendations on a dedicated Twiggy demo deployment.

One isolated synthetic guest, one deterministic chat, no provider LLM calls,
no cart mutations or orders. A safe fallback is not counted as a live-weather pass.
"""
import argparse
import re

from backend.catalogue import Catalogue
from backend.constraints import dish_allowed
from backend.eta import eta_minutes
from backend.models import Profile
from scripts.deployment_smoke import Client

PROFILE=Profile(city="Bengaluru",diet="veg",allergens=["peanut"],budget=500)
MESSAGE="Suggest food for the current weather under 300 no dairy"


def validate_reply(reply, catalogue):
    """Validate response independently of the agent and distinguish live/fallback."""
    assert reply["provider_usage"]["attempts"]==0, "Unexpected LLM call"
    assert reply["mode"]=="deterministic" and reply["planner_status"] in ("not_needed","not_configured"), "Weather path was not deterministic"
    assert reply["order"] is None and not reply["confirmation_required"], "Unexpected checkout"
    assert reply["cart"]["items"]==[] and reply["cart"]["total"]==0, "Unexpected cart mutation"
    assert any(t["name"]=="search_restaurants" and t["status"]=="success" for t in reply["trace"]), "Missing catalogue search"
    picks=reply["suggestions"]
    assert 1<=len(picks)<=3, "No eligible weather suggestions"
    for pick in picks:
        dish=catalogue.dishes[pick["dish_id"]]
        restaurant=catalogue.restaurants[dish.restaurant_id]
        assert restaurant.is_open and restaurant.city==PROFILE.city, "Wrong restaurant availability or city"
        assert dish_allowed(dish,PROFILE,extra_allergens=["dairy"]), "Diet or allergen violation"
        assert pick["name"]==dish.name and pick["restaurant"]==restaurant.name, "Catalogue mismatch"
        assert pick["veg_type"]==dish.veg_type and pick["quantity"]==1, "Wrong option metadata"
        assert pick["price"]==dish.price<=300, "Budget or price mismatch"
        assert pick["eta_minutes"]==eta_minutes(restaurant,dish,PROFILE), "ETA mismatch"
    message=reply["text"]
    if message.startswith("Weather unavailable"):
        return None
    match=re.match(r"^Bengaluru (-?\d+)\s*\u00b0C, (rainy|hot|cool|mild) conditions \(Open-Meteo, CC BY 4\.0\)",message)
    assert match, "Missing explicit Open-Meteo weather evidence"
    temp=int(match.group(1))
    assert -60<=temp<=65, "Implausible temperature"
    assert "https://open-meteo.com/en/license" in message, "Missing weather attribution"
    return temp,match.group(2)


def run(base):
    client=Client(base)
    catalogue=Catalogue.load()
    assert client.api("/health")=={"status":"ok"}
    token=client.api("/api/eval/token","POST",PROFILE.model_dump(mode="json"))["token"]
    try:
        reply=client.api("/api/genie/chat","POST",{"message":MESSAGE},token=token)
        result=validate_reply(reply,catalogue)
        assert client.api("/api/cart",token=token)["items"]==[], "Cart was mutated"
        assert client.api("/api/orders",token=token)==[], "Order was placed"
        print("PASS: weather suggestions respect diet, allergens, budget, ETA and consent; zero LLM calls")
    finally:
        client.request("/api/auth/logout","POST",token=token,expected=204)
    if result is None:
        raise SystemExit("NOT VERIFIED: live weather unavailable; safe time-of-day fallback passed")
    temp,kind=result
    print(f"PASS: live Open-Meteo response for Bengaluru: {temp} C, {kind}; source attribution present")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",default="http://127.0.0.1:8000")
    run(parser.parse_args().base)

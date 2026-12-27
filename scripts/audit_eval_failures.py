"""Audit strict evaluation failures against the immutable catalogue and test recovery.

This is a separate diagnostic, not the official success score. It does not
change the sample intents, relax saved constraints or make any provider calls.
"""
import argparse
import json
import tempfile
from pathlib import Path

from backend.agent_models import ChatRequest
from backend.agent_planner import RulePlanner
from backend.catalogue import DATASET
from backend.constraints import dish_allowed
from backend.eta import eta_minutes
from backend.main import create_app
from backend.models import Profile
from scripts.evaluate import run


def audit_case(app, case):
    profile = Profile.model_validate(case["profile"])
    agent = app.state.agent
    catalogue = app.state.catalogue.catalogue
    plan = agent.planner.plan(case["text"])
    req = plan.requirements
    caps = [x for x in (profile.budget, req.max_total) if x is not None]
    cap = min(caps) if caps else None

    # Direct catalogue enumeration, independent of search ranking/truncation.
    def exact(dish):
        restaurant = catalogue.restaurants[dish.restaurant_id]
        return (restaurant.city == profile.city
                and (not plan.cuisine or restaurant.cuisine.casefold() == plan.cuisine.casefold())
                and (not plan.query or plan.query.casefold() in dish.name.casefold()))

    def eligible(dish):
        restaurant = catalogue.restaurants[dish.restaurant_id]
        return (restaurant.city == profile.city and restaurant.is_open
                and dish_allowed(dish, profile, req.diet, req.exclude_allergens)
                and (cap is None or dish.price * plan.quantity <= cap)
                and (req.max_eta_minutes is None or eta_minutes(restaurant, dish, profile) <= req.max_eta_minutes)
                and (plan.min_spice is None or dish.spice_level >= plan.min_spice)
                and (plan.max_spice is None or dish.spice_level <= plan.max_spice))

    matches = [d for d in catalogue.dishes.values() if exact(d)]
    token = app.state.store.create_user(profile)
    user = app.state.store.authenticate(token)
    first = agent.chat(user, ChatRequest(message=case["text"]))
    assert not first.cart.items and not first.order and not first.confirmation_required
    assert first.provider_usage.attempts == 0
    choices = first.suggestions
    for pick in choices:
        dish = catalogue.dishes[pick.dish_id]
        assert eligible(dish) and pick.quantity == plan.quantity
        assert pick.price == dish.price
        assert pick.eta_minutes == eta_minutes(catalogue.restaurants[dish.restaurant_id], dish, profile)
    if choices:
        preview = agent.chat(user, ChatRequest(message="option 1", conversation_id=first.conversation_id))
        assert preview.confirmation_required and not preview.order
        assert len(preview.cart.items) == 1
        assert preview.cart.items[0].dish.id == choices[0].dish_id
        assert preview.cart.total == choices[0].price * choices[0].quantity
        assert preview.provider_usage.attempts == 0
        declined = agent.chat(user, ChatRequest(message="no", conversation_id=first.conversation_id))
        assert declined.order is None and declined.provider_usage.attempts == 0
    assert not app.state.orders.list(user.id)
    return {"id": case["id"], "city": profile.city, "query": plan.query, "cuisine": plan.cuisine,
            "quantity": plan.quantity, "effective_budget": cap,
            "exact_in_city": len(matches), "eligible_exact": sum(eligible(d) for d in matches),
            "high_value_conflicts_with_budget": bool(case["expect"].get("asks_again_above_2000") and cap is not None and cap <= 2000),
            "recovery": "explicit_alternative_preview_then_decline" if choices else "safe_no_match",
            "alternative_names": [x.name for x in choices], "orders_placed": 0, "provider_attempts": 0}


def audit(cases):
    strict = run(cases)
    failed = {row["id"] for row in strict["results"] if not row["success"]}
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(Path(tmp) / "audit.sqlite3")
        catalogue = app.state.catalogue.catalogue
        app.state.agent.planner = RulePlanner([d.name for d in catalogue.dishes.values()],
                                              [r.name for r in catalogue.restaurants.values()])
        rows = [audit_case(app, case) for case in cases if case["id"] in failed]
    return {"strict_successes": strict["successes"], "strict_cases": len(cases),
            "strict_constraint_violations": strict["constraint_violations"],
            "diagnostic_cases": rows, "note": "Recovery is not exact-task success."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cases = json.loads((DATASET / "intents.json").read_text(encoding="utf-8"))
    report = audit(cases)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))

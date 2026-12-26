"""Preflight the configured Groq planner using a synthetic profile.

Prints only a safe status code, never secrets or raw provider responses.
Run in the same terminal process that holds the private environment variables.
"""
import os
from backend.agent_planner import RulePlanner
from backend.llm_planner import CompatiblePlanner,configured_planner
from backend.models import Profile

def main():
    rules=RulePlanner(["Pani Puri","Masala Dosa"])
    planner=configured_planner(rules)
    if not isinstance(planner,CompatiblePlanner):
        print("FAIL: not_configured (check environment variables in this process)")
        return 1
    if not planner.is_groq:
        print("FAIL: wrong_provider")
        return 1
    plan,mode,status=planner.plan_with_diagnostics(
        "Order something spicy under 300 within 30 minutes, no peanuts, vegetarian",
        [],Profile(city="Bengaluru",diet="veg",allergens=["peanut"],budget=500))
    if mode!="llm":
        print("FAIL: "+status)
        return 1
    print("PASS: Groq returned a valid typed food plan ("+os.environ.get("LLM_MODEL","configured model")+")")
    return 0

if __name__=="__main__":
    raise SystemExit(main())

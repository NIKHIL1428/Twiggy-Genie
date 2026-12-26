"""Verify a configured provider returns a valid plan through the running Genie API.

No provider secret is read by this script. Uses a fresh evaluation account,
requests a cart preview only, and fails if Genie fell back to its deterministic planner.
"""
import argparse
import json
import urllib.request

def run(base):
    def post(path,body,token=None):
        headers={"Content-Type":"application/json","Accept":"application/json"}
        if token:headers["Authorization"]="Bearer "+token
        with urllib.request.urlopen(urllib.request.Request(base+path,method="POST",
                data=json.dumps(body).encode(),headers=headers),timeout=30) as response:
            return json.load(response)
    user=post("/api/eval/token",{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500})
    answer=post("/api/genie/chat",{"message":"Order something spicy under 300 within 30 minutes, no peanuts, vegetarian"},user["token"])
    if answer["mode"]!="llm":
        status=answer.get("planner_status","diagnostics_not_available_restart_server")
        raise SystemExit("FAIL: "+status+" (deterministic fallback; no credentials or provider body displayed)")
    assert answer["order"] is None,"Unexpected order"
    assert answer["confirmation_required"],"Expected cart preview"
    cart=answer["cart"]
    assert cart["items"] and cart["total"]<=300 and cart["eta_minutes"]<=30
    assert all(i["dish"]["veg_type"]=="veg" and "peanut" not in i["dish"]["allergens"] for i in cart["items"])
    print("PASS: live LLM plan, eligible cart preview, no order without consent")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",default="http://127.0.0.1:8000")
    run(p.parse_args().base.rstrip("/"))

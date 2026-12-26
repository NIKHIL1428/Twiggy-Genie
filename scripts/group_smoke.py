"""Local real-HTTP group collaboration smoke test with three synthetic accounts."""
import argparse
import json
import urllib.error
import urllib.request

def run(base):
    def api(path,method="GET",body=None,token=None,expected=200):
        headers={"Accept":"application/json"}
        if body is not None:headers["Content-Type"]="application/json"
        if token:headers["Authorization"]="Bearer "+token
        try:
            with urllib.request.urlopen(urllib.request.Request(base+path,method=method,
                    headers=headers,data=json.dumps(body).encode() if body is not None else None),timeout=15) as response:
                assert response.status==expected,(response.status,expected)
                return json.load(response)
        except urllib.error.HTTPError as e:
            if e.code!=expected:raise
    profile={"city":"Bengaluru","diet":"veg","allergens":[],"budget":3000}
    host,guest,stranger=[api("/api/eval/token","POST",profile)["token"] for _ in range(3)]
    restaurants=api("/api/restaurants/search","POST",{"limit":100},host)
    restaurant=restaurants[0]["restaurant"]["id"]
    created=api("/api/groups","POST",{"restaurant_id":restaurant},host,201)
    group=created["group"];path="/api/groups/"+group["id"]
    api(path,token=stranger,expected=404)
    api("/api/groups/join","POST",{"invite_code":created["invite_code"]},guest)
    cheap=min(group["menu"],key=lambda d:d["price"])
    api(path+"/items/"+cheap["id"],"PUT",{"quantity":1},host)
    shared=api(path+"/items/"+cheap["id"],"PUT",{"quantity":1},guest)
    assert len(shared["members"])==2 and shared["total"]==2*cheap["price"]
    api(path+"/transfer","POST",token=guest,expected=403)
    cart=api(path+"/transfer","POST",token=host)
    assert cart["total"]==shared["total"]
    assert api("/api/orders",token=host)==[]
    assert api("/api/cart",token=guest)["items"]==[]
    preview=api("/api/orders/preview","POST",token=host)
    assert preview["confirmation_id"]
    print("PASS: group membership, shared contributions, host-only transfer and consent boundary")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--base",default="http://127.0.0.1:8000")
    run(p.parse_args().base.rstrip("/"))

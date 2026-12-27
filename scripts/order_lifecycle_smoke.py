"""Verify all five live simulator stages over authenticated SSE without LLM calls.

Run against a dedicated demo/evaluation deployment; creates one simulated order.
"""
import argparse
import json
import time
import urllib.request

from scripts.deployment_smoke import Client


STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def events(stream):
    name, data = None, []
    while True:
        raw = stream.readline()
        if not raw:
            return
        line = raw.decode("utf-8").rstrip("\r\n")
        if not line:
            if name and data:
                yield name, json.loads("\n".join(data))
            name, data = None, []
        elif line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            data.append(line[6:])


def run(base):
    client = Client(base)
    profile = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500}
    token = client.api("/api/eval/token", "POST", profile)["token"]
    try:
        restaurants = client.api("/api/restaurants/search", "POST", {"max_price": 300, "limit": 3}, token=token)
        assert restaurants, "No eligible restaurant in the demo catalogue"
        dish = restaurants[0]["suggested_dishes"][0]["dish"]
        cart = client.api("/api/cart/items", "POST", {"dish_id": dish["id"], "quantity": 1}, token=token)
        assert 0 < cart["total"] <= 300 and cart["checkout_ready"]
        preview = client.api("/api/orders/preview", "POST", token=token)
        assert not preview["requires_extra_confirmation"]
        assert client.api("/api/orders", token=token) == [], "Preview must not place an order"
        placed = client.api("/api/orders/place", "POST", {"confirmation_id": preview["confirmation_id"]}, token=token)
        assert placed["status"] == "PLACED"
        order_id = placed["order_id"]
        path = "/api/orders/" + order_id
        request = urllib.request.Request(client.base + path + "/stream", headers={"Authorization": "Bearer " + token, "Accept": "text/event-stream"})
        started = time.monotonic()
        seen, finished = [], False
        with urllib.request.urlopen(request, timeout=15) as stream:
            assert "text/event-stream" in stream.headers["Content-Type"]
            for name, data in events(stream):
                assert data.get("order_id") == order_id, (name, "unexpected order")
                if name == "order":
                    seen.append(data["status"])
                    assert tuple(seen) == STAGES[:len(seen)], seen
                    print(f"{data['status']} ({time.monotonic() - started:.1f}s)", flush=True)
                elif name == "done":
                    finished = True
                    break
                else:
                    raise AssertionError(f"Unexpected event: {name}")
        assert tuple(seen) == STAGES and finished, (seen, finished)
        assert client.api(path, token=token)["status"] == "DELIVERED"
        assert client.api("/api/orders", token=token)[0]["status"] == "DELIVERED"
        print("PASS: all five authenticated SSE lifecycle stages, terminal event and delivered order history; zero LLM calls")
    finally:
        client.request("/api/auth/logout", "POST", token=token, expected=204)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    run(parser.parse_args().base)

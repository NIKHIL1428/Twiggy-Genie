"""Interactive before/after redeploy check for the demo service, with zero LLM calls.

Keeps generated credentials and record IDs only in process memory. Leave this
terminal running while restarting/redeploying the service with its volume intact.
"""
import argparse
import secrets
from urllib.error import URLError

from scripts.deployment_smoke import Client


def run(base, pause=input):
    client = Client(base)
    assert client.api("/health") == {"status": "ok"}
    credentials = {"email": "persistence-" + secrets.token_hex(12) + "@example.invalid",
                   "password": secrets.token_urlsafe(24)}
    profile = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500,
               "address": "Synthetic persistence test address"}
    tokens = []

    def logout(token):
        try:
            client.request("/api/auth/logout", "POST", token=token, expected=204)
        except (URLError, TimeoutError, ConnectionError, AssertionError):
            print("WARN: test session logout not confirmed", flush=True)

    try:
        original = client.api("/api/auth/signup", "POST", credentials | {"profile": profile}, expected=201)["token"]
        tokens.append(original)
        before_account = client.api("/api/profile", token=original)
        rows = client.api("/api/restaurants/search", "POST", {"max_price": 300, "limit": 3}, token=original)
        assert rows and rows[0]["suggested_dishes"], "No eligible dish for the persistence fixture"
        dish = rows[0]["suggested_dishes"][0]["dish"]
        add = {"dish_id": dish["id"], "quantity": 1}
        client.api("/api/cart/items", "POST", add, token=original)
        # Checkout is handled deterministically; it does not invoke the provider.
        preview = client.api("/api/genie/chat", "POST", {"message": "checkout"}, token=original)
        assert preview["confirmation_required"] and preview["order"] is None
        assert preview["provider_usage"]["attempts"] == 0
        conversation = preview["conversation_id"]
        placed = client.api("/api/genie/chat", "POST", {"message": "yes", "conversation_id": conversation}, token=original)
        assert placed["order"] and placed["provider_usage"]["attempts"] == 0
        order = placed["order"]
        assert order["status"] == "PLACED"
        # Leave a separate item in the cart after checkout clears the original bag.
        before_cart = client.api("/api/cart/items", "POST", add, token=original)
        assert before_cart["items"] and before_cart["checkout_ready"]
        path = "/api/genie/conversations/" + conversation
        before_history = client.api(path, token=original)
        assert before_history["last_order"]["order_id"] == order["order_id"]
        assert len(before_history["messages"]) == 4
        print("BEFORE PASS: synthetic account, authenticated session, nonempty cart, conversation and simulated order created", flush=True)
        print("Leave this PowerShell window open. Redeploy Railway without removing its mounted volume.", flush=True)
        print("Wait for the new deployment to become Active/healthy, then return here.", flush=True)
        pause("Press Enter ONLY after the redeployment is complete: ")

        assert client.api("/health") == {"status": "ok"}
        assert client.api("/api/profile", token=original) == before_account, "Original session or account did not survive"
        print("AFTER PASS: original bearer session and profile persisted", flush=True)
        fresh = client.api("/api/auth/login", "POST", credentials)["token"]
        tokens.append(fresh)
        assert client.api("/api/profile", token=fresh) == before_account, "Fresh login did not restore the account"
        print("AFTER PASS: fresh login restored the same user ID and profile", flush=True)
        assert client.api("/api/cart", token=fresh) == before_cart, "Cart items, totals or revision changed"
        print("AFTER PASS: nonempty cart, amount and revision persisted", flush=True)
        history = client.api(path, token=fresh)
        assert history["conversation_id"] == conversation and history["messages"] == before_history["messages"]
        assert history["last_order"]["order_id"] == order["order_id"]
        print("AFTER PASS: conversation and order association persisted", flush=True)
        orders = client.api("/api/orders", token=fresh)
        assert len(orders) == 1 and orders[0]["order_id"] == order["order_id"]
        assert orders[0]["snapshot"] == order["snapshot"] and orders[0]["placed_at"] == order["placed_at"]
        assert orders[0]["status"] in ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
        print("AFTER PASS: order ID, immutable snapshot and placement time persisted", flush=True)
        print("PASS: all five persistence checks after operator-confirmed redeployment; zero LLM calls", flush=True)
    finally:
        for token in tokens:
            logout(token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    run(parser.parse_args().base)

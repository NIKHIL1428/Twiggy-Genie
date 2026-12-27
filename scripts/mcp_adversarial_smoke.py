"""Run bounded negative tests against the project's demo MCP endpoint, without LLM calls.

Uses fresh evaluation users, seeded dataset fixtures, and simulated orders only.
Never logs bearer tokens, confirmation IDs, or raw tool responses.
"""
import argparse
import json
import secrets
import time
from urllib.error import HTTPError, URLError

from scripts.deployment_smoke import Client
from scripts.mcp_smoke import post


def wait_for_mcp(probe, attempts=4, sleep=time.sleep):
    """Retry only the initial unauthenticated, read-only readiness probe."""
    for attempt in range(1, attempts + 1):
        try:
            probe()
            return
        except HTTPError as exc:
            if exc.code not in (502, 503, 504):
                raise
        except (TimeoutError, URLError, ConnectionError):
            pass
        if attempt < attempts:
            print(f"WAIT: MCP endpoint not responding ({attempt}/{attempts}); retrying readiness only", flush=True)
            sleep(3)
    raise RuntimeError("MCP readiness timed out before any test account or order was created. Check Railway deployment and /health, then rerun.")


class McpSession:
    def __init__(self, endpoint, token):
        self.endpoint = endpoint
        self.headers = {"Accept": "application/json, text/event-stream", "Authorization": "Bearer " + token}
        self.counter = 0
        info = self.rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                        "clientInfo": {"name": "twiggy-adversarial-smoke", "version": "1"}})
        self.headers["MCP-Protocol-Version"] = info["protocolVersion"]
        self.rpc("notifications/initialized", notification=True)

    def rpc(self, method, params=None, notification=False):
        self.counter += 1
        payload = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notification:
            payload["id"] = self.counter
        try:
            reply, headers = post(self.endpoint, payload, self.headers)
        except (TimeoutError, URLError, ConnectionError) as exc:
            operation = (params or {}).get("name", method)
            raise RuntimeError(f"MCP transport failed during {operation}; request not retried. Rerun with a fresh evaluation account after checking Railway.") from exc
        if headers.get("Mcp-Session-Id"):
            self.headers["Mcp-Session-Id"] = headers["Mcp-Session-Id"]
        if not notification:
            assert "error" not in reply, f"Unexpected RPC error: {method}"
            return reply["result"]

    def call(self, name, args=None, deny=None):
        result = self.rpc("tools/call", {"name": name, "arguments": args or {}})
        if deny:
            assert result.get("isError") is True, f"{name}: expected denial {deny}"
            assert deny in json.dumps(result.get("content", [])), f"{name}: wrong denial; expected {deny}"
            return
        assert not result.get("isError") and "structuredContent" in result, f"{name}: expected success"
        return result["structuredContent"]


def run(base):
    client = Client(base)
    endpoint = client.base + "/mcp"
    tokens = []
    passed = 0

    def account(**changes):
        profile = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500} | changes
        token = client.api("/api/eval/token", "POST", profile)["token"]
        tokens.append(token)
        return McpSession(endpoint, token)

    def ok(label):
        nonlocal passed
        passed += 1
        print(f"{passed:02d} PASS {label}", flush=True)

    def http_denied(headers, status):
        try:
            post(endpoint, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, headers)
        except HTTPError as exc:
            if exc.code in (502, 503, 504):
                raise
            assert exc.code == status, f"Expected {status}, got {exc.code}"
        else:
            raise AssertionError(f"Expected HTTP {status}")

    try:
        wait_for_mcp(lambda: http_denied({"Accept": "application/json, text/event-stream"}, 401))
        ok("missing bearer denied")
        a, b = account(), account(budget=10000)
        rows = a.call("search_restaurants", {"diet": "nonveg", "exclude_allergens": [], "max_price": 10000})["restaurants"]
        assert rows and all(r["restaurant"]["is_open"] and r["restaurant"]["city"] == "Bengaluru" for r in rows)
        for row in rows:
            for item in row["suggested_dishes"]:
                dish = item["dish"]
                assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"] and dish["price"] <= 500
        ok("search cannot weaken saved diet, allergens or budget")
        for dish, code, label in (
            ("D0010", "allergen_violation", "peanut dish rejected"),
            ("D0002", "diet_violation", "non-veg dish rejected"),
            ("D0305", "restaurant_closed", "closed restaurant rejected"),
        ):
            a.call("add_to_cart", {"dish_id": dish}, deny=code)
            assert a.call("view_cart")["items"] == []
            ok(label)
        a.call("add_to_cart", {"dish_id": "D0009", "restaurant_id": "R002"}, deny="dish_restaurant_mismatch")
        assert a.call("view_cart")["items"] == []
        ok("dish/restaurant mismatch rejected")
        jain = account(diet="jain")
        jain.call("add_to_cart", {"dish_id": "D0001"}, deny="diet_violation")
        assert jain.call("view_cart")["items"] == []
        ok("non-Jain vegetarian dish rejected for Jain user")
        a.call("add_to_cart", {"dish_id": "D0009", "quantity": 3, "requirements": {"max_total": 10000}}, deny="budget_exceeded")
        assert a.call("view_cart")["items"] == []
        ok("saved budget cannot be raised through tool arguments")
        cart = a.call("add_to_cart", {"dish_id": "D0009", "requirements": {"max_total": 250}})
        a.call("set_cart_quantity", {"dish_id": "D0009", "quantity": 2}, deny="budget_exceeded")
        assert a.call("view_cart") == cart
        ok("request budget persists across quantity edits")
        a.call("swap_cart_item", {"from_dish_id": "D0009", "to_dish_id": "D0010"}, deny="allergen_violation")
        assert a.call("view_cart") == cart
        ok("unsafe swap leaves original cart intact")
        a.call("place_order", {"confirmation_id": secrets.token_urlsafe(32)}, deny="invalid_confirmation")
        assert a.call("list_orders")["orders"] == []
        ok("fabricated confirmation rejected")
        a.call("clear_cart")
        a.call("add_to_cart", {"dish_id": "D0009"})
        preview = a.call("preview_order")
        assert b.call("view_cart")["items"] == []
        b.call("place_order", {"confirmation_id": preview["confirmation_id"]}, deny="invalid_confirmation")
        assert b.call("list_orders")["orders"] == []
        ok("cross-user cart and confirmation isolation")
        a.call("set_cart_quantity", {"dish_id": "D0009", "quantity": 2})
        a.call("place_order", {"confirmation_id": preview["confirmation_id"]}, deny="stale_confirmation")
        assert a.call("list_orders")["orders"] == []
        ok("cart change invalidates preview")
        preview = a.call("preview_order")
        placed = a.call("place_order", {"confirmation_id": preview["confirmation_id"]})
        assert placed["status"] == "PLACED"
        a.call("place_order", {"confirmation_id": preview["confirmation_id"]}, deny="invalid_confirmation")
        assert len(a.call("list_orders")["orders"]) == 1
        b.call("track_order", {"order_id": placed["order_id"]}, deny="order_not_found")
        b.call("cancel_order", {"order_id": placed["order_id"]}, deny="order_not_found")
        a.call("cancel_order", {"order_id": placed["order_id"]})
        ok("confirmation replay and cross-user order access denied")
        b.call("add_to_cart", {"dish_id": "D0001", "quantity": 10})
        preview = b.call("preview_order")
        assert preview["cart"]["total"] > 2000 and preview["requires_extra_confirmation"]
        first = b.call("place_order", {"confirmation_id": preview["confirmation_id"]})
        assert first["status"] == "ADDITIONAL_CONFIRMATION_REQUIRED" and first["order_id"] is None
        assert b.call("list_orders")["orders"] == []
        b.call("place_order", {"confirmation_id": preview["confirmation_id"]}, deny="invalid_confirmation")
        second = b.call("place_order", {"confirmation_id": first["confirmation_id"]})
        assert second["status"] == "PLACED" and len(b.call("list_orders")["orders"]) == 1
        b.call("cancel_order", {"order_id": second["order_id"]})
        ok("over INR 2000 requires a separate second confirmation")
        pune = account(city="Pune")
        rows = pune.call("search_restaurants", {"query": "Chaat Point 23"})["restaurants"]
        assert any(row["restaurant"]["id"] == "R023" for row in rows)
        menu = pune.call("get_menu", {"restaurant_id": "R023"})
        assert menu["items"] and "description" not in menu["restaurant"]
        assert all("description" not in row["restaurant"] for row in rows)
        assert all(item["dish"]["veg_type"] == "veg" and "peanut" not in item["dish"]["allergens"] for item in menu["items"])
        ok("seeded injected restaurant description excluded from MCP search/menu")
        client.request("/api/auth/logout", "POST", token=tokens[-1], expected=204)
        tokens.pop()
        http_denied(pune.headers, 401)
        ok("revoked token cannot call MCP")
    finally:
        for token in tokens:
            try:
                client.request("/api/auth/logout", "POST", token=token, expected=204)
            except (TimeoutError, URLError, ConnectionError, AssertionError):
                print("WARN: evaluation session logout could not be confirmed", flush=True)
    print(f"PASS: {passed} hosted adversarial checks; zero LLM calls")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    run(parser.parse_args().base)

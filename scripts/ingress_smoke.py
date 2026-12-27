"""Bounded hosted application-ingress test using a single isolated demo account.

No load test, provider requests, or attempts to exhaust shared/global limits.
Run after the ingress middleware deployment is active.
"""
import argparse
import json
import urllib.request
from urllib.error import HTTPError

from scripts.deployment_smoke import Client


def run(base):
    client = Client(base)
    profile = {"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 500}
    token = client.api("/api/eval/token", "POST", profile)["token"]
    try:
        def chat(payload):
            request = urllib.request.Request(client.base + "/api/genie/chat", method="POST",
                data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
            try:
                with urllib.request.urlopen(request, timeout=15) as response:
                    return response.status, response.headers, json.load(response)
            except HTTPError as exc:
                with exc:
                    return exc.code, exc.headers, json.load(exc)

        status, _, _ = chat({"message": "x" * 65537})
        assert status == 413, f"Expected payload limit 413, got {status}"
        print("PASS: oversized request rejected before chat execution (413)", flush=True)
        conversation = None
        # Exactly 21 requests at most; never retry and never target global quota.
        for i in range(21):
            status, headers, body = chat({"message": "cart", "conversation_id": conversation})
            if status == 429:
                assert body.get("code") == "ingress_rate_limit" and int(headers.get("Retry-After", "0")) > 0
                assert i == 20, f"Unexpected early limit after {i} successful chats; retry later with a fresh account"
                print("PASS: 20 deterministic chats admitted, 21st denied with Retry-After (429)", flush=True)
                break
            assert status == 200, f"Unexpected status {status} on chat {i+1}"
            assert body["provider_usage"]["attempts"] == 0 and body["order"] is None
            conversation = body["conversation_id"]
        else:
            raise AssertionError("Rate limit not observed within bounded probe; check active revision or slow network")
        assert client.api("/health") == {"status": "ok"}
        assert client.api("/api/cart", token=token)["items"] == []
        print("PASS: health and read-only cart remain available; zero LLM calls", flush=True)
    finally:
        client.request("/api/auth/logout", "POST", token=token, expected=204)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    run(parser.parse_args().base)

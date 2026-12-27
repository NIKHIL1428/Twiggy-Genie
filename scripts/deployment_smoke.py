"""Verify a running Twiggy evaluation deployment without calling the LLM.

Creates a disposable test account and logs it out. No real orders are placed.
Run on a dedicated evaluation deployment, not a production customer system.
"""
import argparse
import json
import secrets
import urllib.request
from urllib.error import HTTPError
from urllib.parse import urlsplit

ASSETS=("styles.css","design.css","stream.js","voice.js","groups.js","app.js","favicon.png","twiggy-logo-web.png","genie-bowl.jpg","bag.svg")


def validated_base(base):
    parsed=urlsplit(base)
    if parsed.scheme not in ("https","http") or not parsed.hostname:
        raise ValueError("Use an absolute HTTP(S) URL.")
    if parsed.scheme=="http" and parsed.hostname not in ("localhost","127.0.0.1","::1"):
        raise ValueError("Use HTTPS for a remote deployment.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ("","/"):
        raise ValueError("Use the deployment origin without credentials, path, or query.")
    return base.rstrip("/")


class Client:
    def __init__(self,base):
        self.base=validated_base(base)

    def request(self,path,method="GET",body=None,token=None,expected=200):
        headers={}
        if body is not None:
            headers["Content-Type"]="application/json"
        if token:
            headers["Authorization"]="Bearer "+token
        request=urllib.request.Request(self.base+path,method=method,headers=headers,
            data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(request,timeout=15) as response:
                status=response.status
                data=response.read()
        except HTTPError as exc:
            status=exc.code
            data=b""
        assert status==expected,f"{method} {path}: expected {expected}, got {status}"
        return data

    def api(self,*args,**kwargs):
        raw=self.request(*args,**kwargs)
        return json.loads(raw) if raw else None


def run(base):
    client=Client(base)
    assert client.api("/health")=={"status":"ok"}
    assert b"Twiggy Genie | Your food concierge" in client.request("/")
    for asset in ASSETS:
        assert client.request("/assets/"+asset),f"Empty asset: {asset}"
    profile={"diet":"veg","allergens":["peanut"],"city":"Delhi","budget":500}
    email="deployment-"+secrets.token_hex(8)+"@example.invalid"
    password=secrets.token_urlsafe(18)
    created=client.api("/api/auth/signup","POST",{"email":email,"password":password,"profile":profile},expected=201)["token"]
    logged=client.api("/api/auth/login","POST",{"email":email,"password":password})["token"]
    try:
        assert client.api("/api/profile",token=created)["id"]==client.api("/api/profile",token=logged)["id"]
        assert client.api("/api/orders",token=logged)==[]
        guest=client.api("/api/eval/token","POST",profile)["token"]
        try:
            assert client.api("/api/profile",token=guest)["id"]!=client.api("/api/profile",token=logged)["id"]
            assert client.api("/api/cart",token=guest)["items"]==[]
        finally:
            client.request("/api/auth/logout","POST",token=guest,expected=204)
        client.request("/api/profile",expected=401)
    finally:
        client.request("/api/auth/logout","POST",token=created,expected=204)
        client.request("/api/auth/logout","POST",token=logged,expected=204)
    client.request("/api/profile",token=logged,expected=401)
    print("PASS: health, public web assets, fresh signup/login, isolated eval account and revoked tokens")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",default="http://127.0.0.1:8000")
    run(parser.parse_args().base)

"""Exercise a running MCP server with actual Streamable HTTP JSON-RPC requests."""
import argparse
import json
import urllib.error
import urllib.request

REQUIRED={"search_restaurants","get_menu","add_to_cart","view_cart","preview_order","place_order","track_order","cancel_order"}

def post(url,payload,headers=None):
    request=urllib.request.Request(url,data=json.dumps(payload).encode(),
        headers={"Content-Type":"application/json",**(headers or {})},method="POST")
    with urllib.request.urlopen(request,timeout=15) as response:
        body=response.read()
        if not body:
            return {},response.headers
        if "text/event-stream" in response.headers.get("Content-Type",""):
            events=[line[5:].strip() for line in body.decode().splitlines() if line.startswith("data:")]
            return json.loads(events[-1]),response.headers
        return json.loads(body),response.headers

def run(base):
    endpoint=base.rstrip("/")+"/mcp"
    try:
        post(endpoint,{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}},
             {"Accept":"application/json, text/event-stream"})
        raise AssertionError("Unauthenticated MCP request was not rejected")
    except urllib.error.HTTPError as e:
        assert e.code==401,e.code
    account,_=post(base.rstrip("/")+"/api/eval/token",{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500})
    headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+account["token"]}
    counter=0
    def rpc(method,params=None,notification=False):
        nonlocal counter
        counter+=1
        payload={"jsonrpc":"2.0","method":method,"params":params or {}}
        if not notification:
            payload["id"]=counter
        reply,h=post(endpoint,payload,headers)
        session=h.get("Mcp-Session-Id")
        if session:
            headers["Mcp-Session-Id"]=session
        if notification:
            return
        assert "error" not in reply,reply.get("error")
        return reply["result"]
    init=rpc("initialize",{"protocolVersion":"2025-11-25","capabilities":{},
        "clientInfo":{"name":"twiggy-http-smoke","version":"1"}})
    headers["MCP-Protocol-Version"]=init["protocolVersion"]
    rpc("notifications/initialized",notification=True)
    tools={tool["name"]:tool for tool in rpc("tools/list")["tools"]}
    assert REQUIRED<=tools.keys(),REQUIRED-tools.keys()
    for name in REQUIRED:
        schema=tools[name]["inputSchema"]
        assert "ctx" not in schema.get("properties",{}),name
        assert "user_id" not in schema.get("properties",{}),name
        assert tools[name].get("outputSchema"),f"Missing output schema for {name}"
    def call(name,args=None):
        result=rpc("tools/call",{"name":name,"arguments":args or {}})
        assert not result.get("isError"),(name,result)
        assert "structuredContent" in result,name
        return result["structuredContent"]
    assert call("search_restaurants",{"limit":3})["restaurants"]
    assert call("get_menu",{"restaurant_id":"R001"})["items"]
    assert call("add_to_cart",{"dish_id":"D0001","quantity":1})["total"]==343
    assert call("view_cart")["total"]==343
    preview=call("preview_order")
    order=call("place_order",{"confirmation_id":preview["confirmation_id"]})
    assert order["status"]=="PLACED"
    order_id=order["order_id"]
    assert call("track_order",{"order_id":order_id})["order_id"]==order_id
    assert call("cancel_order",{"order_id":order_id})["status"]=="CANCELLED"
    print("PASS: bearer protection, exact required tool names, typed schemas and all eight MCP calls")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--base",default="http://127.0.0.1:8000")
    run(parser.parse_args().base)

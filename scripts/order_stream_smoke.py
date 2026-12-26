"""Verify live order SSE over the running local HTTP server using fresh demo users."""
import argparse
import json
import urllib.error
import urllib.request

def run(base):
    def request(path,method="GET",body=None,token=None,accept="application/json"):
        headers={"Accept":accept}
        if token: headers["Authorization"]="Bearer "+token
        if body is not None: headers["Content-Type"]="application/json"
        return urllib.request.urlopen(urllib.request.Request(base+path,method=method,
               data=json.dumps(body).encode() if body is not None else None,headers=headers),timeout=15)
    def api(path,method="GET",body=None,token=None):
        with request(path,method,body,token) as response:
            return json.load(response)
    def expect_status(path,token,status):
        try:
            with request(path,token=token):
                raise AssertionError("Expected HTTP "+str(status))
        except urllib.error.HTTPError as error:
            assert error.code==status,(error.code,status)
    def event(stream):
        name=None
        data=[]
        while True:
            line=stream.readline().decode("utf-8")
            if not line: raise AssertionError("Event stream ended before expected event")
            line=line.rstrip("\r\n")
            if not line:
                if name and data: return name,json.loads("\n".join(data))
                name=None;data=[]
            elif line.startswith("event: "): name=line[7:]
            elif line.startswith("data: "): data.append(line[6:])
    profile={"city":"Bengaluru","diet":"veg","allergens":[],"budget":500}
    token=api("/api/eval/token","POST",profile)["token"]
    other=api("/api/eval/token","POST",profile)["token"]
    initial=api("/api/genie/chat","POST",{"message":"order spicy food under 300"},token)
    assert initial["confirmation_required"] and initial["order"] is None,initial["text"]
    placed=api("/api/genie/chat","POST",{"message":"yes","conversation_id":initial["conversation_id"]},token)
    order_id=placed["order"]["order_id"]
    path="/api/orders/"+order_id+"/stream"
    expect_status(path,None,401)
    expect_status(path,other,404)
    with request(path,token=token,accept="text/event-stream") as stream:
        assert "text/event-stream" in stream.headers["Content-Type"]
        name,data=event(stream)
        assert name=="order" and data["order_id"]==order_id and data["status"] in ("PLACED","ACCEPTED","PREPARING")
        cancelled=api("/api/orders/"+order_id+"/cancel","POST",token=token)
        assert cancelled["status"]=="CANCELLED"
        while True:
            name,data=event(stream)
            if name=="done": break
            assert name=="order",name
            if data["status"]=="CANCELLED": break
        assert name=="order" and data["status"]=="CANCELLED"
        assert event(stream)[0]=="done"
    print("PASS: authenticated order SSE, cross-user denial, cancellation update and terminal event")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--base",default="http://127.0.0.1:8000")
    run(parser.parse_args().base.rstrip("/"))

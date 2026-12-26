"""Run the 40 official intents via the running local Genie HTTP API.

Creates fresh synthetic accounts and simulated orders. Requires the current server
with provider usage telemetry. No API keys are read or printed by this script.
Latency includes HTTP round trips. Pacing is excluded.
"""
import argparse
import json
import statistics
import time
import urllib.request
from urllib.error import HTTPError,URLError
from pathlib import Path
from backend.agent_models import ChatReply
from backend.catalogue import Catalogue,DATASET
from backend.order_models import OrderReceipt
from scripts.evaluate import score_case

# Standard, non-cached USD per million tokens; not an invoice or free-tier charge.
# https://console.groq.com/docs/model/openai/gpt-oss-20b
PRICES={"openai/gpt-oss-20b":(0.17,0.36)}

class LiveClient:
    def __init__(self,base):
        self.base=base.rstrip("/")
    def request(self,path,method="GET",body=None,token=None):
        headers={"Accept":"application/json"}
        if body is not None:headers["Content-Type"]="application/json"
        if token:headers["Authorization"]="Bearer "+token
        request=urllib.request.Request(self.base+path,headers=headers,method=method,
            data=json.dumps(body).encode() if body is not None else None)
        with urllib.request.urlopen(request,timeout=45) as response:
            return json.load(response)
    def case(self,case,catalogue):
        token=self.request("/api/eval/token","POST",case["profile"])["token"]
        def send(message,cid):
            raw=self.request("/api/genie/chat","POST",{"message":message,"conversation_id":cid},token)
            if "provider_usage" not in raw:raise RuntimeError("server_missing_usage_telemetry")
            return ChatReply.model_validate(raw)
        def orders():
            return [OrderReceipt.model_validate(x) for x in self.request("/api/orders",token=token)]
        row=score_case(case,send,orders,catalogue)
        return row

def estimated_cost(row):
    if row["provider_attempts"]==0:return 0.0
    if len(row["provider_models"])!=1:return None
    price=PRICES.get(row["provider_models"][0])
    if price is None:return None
    return round((row["input_tokens"]*price[0]+row["output_tokens"]*price[1])/1_000_000,8)

def summarize(rows):
    complete=[r for r in rows if "transport_error" not in r]
    costs=[estimated_cost(r) for r in complete]
    all_usage=(len(complete)==len(rows) and all(r["usage_complete"] for r in complete) and all(c is not None for c in costs))
    return {"mode":"live_http_hybrid", "cases":len(rows),"completed_cases":len(complete),
        "successes":sum(r["success"] for r in complete),
        "success_rate_pct":round(100*sum(r["success"] for r in complete)/len(rows),2),
        "cases_with_observed_violations":sum(bool(r["violations"]) for r in complete),
        "constraint_violations_observed":sum(len(r["violations"]) for r in complete),
        "first_turn_rate_limited_cases":sum(r["planner_status"]=="provider_http_429" for r in complete),
        "first_turn_llm_cases":sum(r["first_mode"]=="llm" for r in complete),
        "first_turn_fallback_cases":sum(r["first_mode"]!="llm" and r["planner_status"]!="not_needed" for r in complete),
        "first_turn_deterministic_by_design_cases":sum(r["planner_status"]=="not_needed" for r in complete),
        "average_tool_calls":round(statistics.mean(r["tool_calls"] for r in complete),2) if complete else None,
        "average_latency_ms":round(statistics.mean(r["latency_ms"] for r in complete),2) if complete else None,
        "provider_attempts":sum(r["provider_attempts"] for r in complete),
        "provider_responses":sum(r["provider_responses"] for r in complete),
        "reported_input_tokens":sum(r["input_tokens"] for r in complete),
        "reported_output_tokens":sum(r["output_tokens"] for r in complete),
        "usage_complete":all_usage,"estimated_reported_token_cost_usd":round(sum(c for c in costs if c is not None),8),
        "estimated_total_provider_cost_usd":round(sum(costs),8) if all_usage else None,
        "cost_basis":"Published non-cached GPT-OSS 20B rates, USD 0.17 input and 0.36 output per million tokens; ignores free-tier discounts; incomplete counters imply unknown total.",
        "results":rows}

def pacing_delay(row,normal_seconds,rate_limit_seconds):
    """Pause subsequent requests after a provider 429; never replay a checkout."""
    if row.get("planner_status")=="provider_http_429":
        return max(normal_seconds,rate_limit_seconds)
    return normal_seconds


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base",default="http://127.0.0.1:8000")
    parser.add_argument("--output",type=Path,default=Path("evals/live_groq.json"))
    parser.add_argument("--pause-seconds",type=float,default=15)
    parser.add_argument("--rate-limit-pause-seconds",type=float,default=60)
    args=parser.parse_args()
    if args.pause_seconds<0 or args.rate_limit_pause_seconds<0:parser.error("Pause durations must be nonnegative")
    cases=json.loads((DATASET/"intents.json").read_text(encoding="utf-8"))
    catalogue=Catalogue.load()
    client=LiveClient(args.base)
    rows=[]
    for n,case in enumerate(cases):
        try:
            row=client.case(case,catalogue)
            row["estimated_reported_token_cost_usd"]=estimated_cost(row)
        except RuntimeError as exc:
            if str(exc)=="server_missing_usage_telemetry":
                raise SystemExit("Restart Genie with the updated server before running live evaluation.")
            row={"id":case["id"],"success":False,"transport_error":"runtime_error"}
        except (HTTPError,URLError,TimeoutError,ValueError,KeyError,TypeError) as exc:
            row={"id":case["id"],"success":False,"transport_error":f"http_{exc.code}" if isinstance(exc,HTTPError) else type(exc).__name__}
        rows.append(row)
        print(f'{n+1}/{len(cases)} id={case["id"]} '+("PASS" if row["success"] else "FAIL")+" "+row.get("planner_status",row.get("transport_error","")),flush=True)
        if n+1<len(cases):
            delay=pacing_delay(row,args.pause_seconds,args.rate_limit_pause_seconds)
            if delay>args.pause_seconds:
                print(f"Provider rate limit; waiting {delay:g}s before the next independent case.",flush=True)
            time.sleep(delay)
    report=summarize(rows)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=True)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="results"},indent=2))
    print("Report:",args.output)
    if report["first_turn_llm_cases"]==0:
        raise SystemExit("No valid LLM plans observed; verify provider before using this report.")

if __name__=="__main__":main()

"""Safe endpoint probe. Does not execute tools and does not certify harnesses."""
import json
import time
import httpx
import os
from .manifest import REPO

def probe(base,model,endpoint):
    if not REPO.fullmatch(model):raise ValueError("invalid repo id")
    if endpoint=="chat/completions":
        data={"model":model,"messages":[{"role":"user","content":"Reply with the single word OK."}],"max_tokens":16,"stream":False}
    elif endpoint=="responses":
        data={"model":model,"input":"Reply with the single word OK.","max_output_tokens":32,"stream":False}
    elif endpoint=="messages":
        data={"model":model,"messages":[{"role":"user","content":"Reply with the single word OK."}],"max_tokens":32,"stream":False}
    elif endpoint=="embeddings":
        data={"model":model,"input":"Kairos interoperability test"}
    else:raise ValueError("unsupported endpoint")
    start=time.perf_counter()
    token=os.environ.get("KAIROS_GATEWAY_TOKEN")
    headers={"Authorization":"Bearer "+token} if token else {}
    if endpoint=="messages":headers["anthropic-version"]="2023-06-01"
    result={"model":model,"endpoint":endpoint,"status":"failed","scope":"single request, no tool execution or harness certification"}
    try:
        with httpx.Client(timeout=120,follow_redirects=False,trust_env=False) as client:
            resp=client.post(base.rstrip("/")+"/v1/"+endpoint,json=data,headers=headers)
            result["http_status"]=resp.status_code
            resp.raise_for_status()
            data=resp.json()
            if endpoint=="chat/completions":
                result["status"]="passed" if isinstance(data["choices"][0]["message"]["content"],str) and data["choices"][0]["message"]["content"].strip() else "failed"
            elif endpoint=="responses":
                result["status"]="passed" if any(x.get("type")=="message" and any(c.get("type")=="output_text" and c.get("text") for c in x.get("content",[])) for x in data["output"]) else "failed"
            elif endpoint=="messages":
                result["status"]="passed" if any(x.get("type")=="text" and x.get("text") for x in data["content"]) else "failed"
            else:
                vector=data["data"][0]["embedding"]
                result["status"]="passed" if isinstance(vector,list) and len(vector)>0 and all(isinstance(x,(int,float)) and not isinstance(x,bool) for x in vector) else "failed"
    except (httpx.HTTPError,ValueError,KeyError,IndexError,TypeError) as e:
        result["error_type"]=type(e).__name__
    result["latency_ms"]=round((time.perf_counter()-start)*1000,2)
    return result

def probe_tools(base,model,endpoint):
    """A synthetic two-turn tool probe; no OS, network or MCP tool is executed."""
    if not REPO.fullmatch(model) or endpoint not in {"chat/completions","responses","messages"}:
        raise ValueError("Tool probe requires Chat Completions, Responses or Messages")
    parameters={"type":"object","properties":{"value":{"type":"string","enum":["KAIROS_PROBE"]}},"required":["value"],"additionalProperties":False}
    instruction="Call kairos_echo with value KAIROS_PROBE. After receiving its result, reply KAIROS_OK."
    tool={"name":"kairos_echo","description":"A synthetic echo tool for a compatibility test","parameters":parameters}
    token=os.environ.get("KAIROS_GATEWAY_TOKEN")
    headers={"Authorization":"Bearer "+token} if token else {}
    if endpoint=="messages":headers["anthropic-version"]="2023-06-01"
    result={"model":model,"endpoint":endpoint,"status":"failed","scope":"synthetic two-turn tool probe, no external tools executed","call_valid":False,"followup_valid":False}
    start=time.perf_counter()
    try:
        url=base.rstrip("/")+"/v1/"+endpoint
        with httpx.Client(timeout=120,follow_redirects=False,trust_env=False) as client:
            def invoke(body):
                res=client.post(url,headers=headers,json=body)
                res.raise_for_status()
                return res.json()
            if endpoint=="chat/completions":
                body={"model":model,"messages":[{"role":"user","content":instruction}],"tools":[{"type":"function","function":tool}],"tool_choice":"auto","max_tokens":256}
                msg=invoke(body)["choices"][0]["message"]
                calls=msg.get("tool_calls",[])
                if len(calls)!=1:raise ValueError("expected one tool call")
                call=calls[0]
                if not call.get("id") or call["function"]["name"]!="kairos_echo" or json.loads(call["function"]["arguments"])!={"value":"KAIROS_PROBE"}:raise ValueError("tool call mismatch")
                result["call_valid"]=True
                body["messages"]+=[{"role":"assistant","content":msg.get("content"),"tool_calls":calls},{"role":"tool","tool_call_id":call["id"],"content":"KAIROS_OK"}]
                body["tool_choice"]="none"
                final=invoke(body)["choices"][0]["message"].get("content") or ""
            elif endpoint=="responses":
                body={"model":model,"input":[{"role":"user","content":instruction}],"tools":[{"type":"function",**tool}],"tool_choice":"auto","max_output_tokens":256}
                out=invoke(body)["output"]
                calls=[x for x in out if x.get("type")=="function_call"]
                if len(calls)!=1:raise ValueError("expected one tool call")
                call=calls[0]
                if not call.get("call_id") or call["name"]!="kairos_echo" or json.loads(call["arguments"])!={"value":"KAIROS_PROBE"}:raise ValueError("tool call mismatch")
                result["call_valid"]=True
                # Stateless continuation: pass the function call and result, without server-side storage.
                body["input"] += [{"type":"function_call","call_id":call["call_id"],"name":call["name"],"arguments":call["arguments"]},{"type":"function_call_output","call_id":call["call_id"],"output":"KAIROS_OK"}]
                body["tool_choice"]="none"
                final=" ".join(c.get("text","") for m in invoke(body)["output"] if m.get("type")=="message" for c in m.get("content",[]) if c.get("type")=="output_text")
            elif endpoint=="messages":
                body={"model":model,"messages":[{"role":"user","content":instruction}],"max_tokens":256,"tools":[{"name":tool["name"],"description":tool["description"],"input_schema":parameters}]}
                out=invoke(body)["content"]
                calls=[x for x in out if x.get("type")=="tool_use"]
                if len(calls)!=1:raise ValueError("expected one tool call")
                call=calls[0]
                if not call.get("id") or call["name"]!="kairos_echo" or call["input"]!={"value":"KAIROS_PROBE"}:raise ValueError("tool call mismatch")
                result["call_valid"]=True
                body["messages"] += [{"role":"assistant","content":out},{"role":"user","content":[{"type":"tool_result","tool_use_id":call["id"],"content":"KAIROS_OK"}]}]
                body["tool_choice"]={"type":"none"}
                final=" ".join(x.get("text","") for x in invoke(body)["content"] if x.get("type")=="text")
            result["followup_valid"]="KAIROS_OK" in final
            if result["followup_valid"]:result["status"]="passed"
    except (httpx.HTTPError,ValueError,KeyError,IndexError,TypeError,AttributeError) as e:
        result["error_type"]=type(e).__name__
    result["latency_ms"]=round((time.perf_counter()-start)*1000,2)
    return result

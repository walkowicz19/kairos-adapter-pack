"""Native protocol gateway with bounded queues and per-model routing.
No protocol conversion or tool execution; only explicit upstreams are reachable.
"""
import asyncio
import hmac
import json
import os
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse, Response
from .routing import compile_routes
from .policy import validate_profile,prepare_request

MAX_RESPONSE=16*1024*1024

def check_config(cfg):
    banks,routes,paths,max_parallel=compile_routes(cfg)
    if int(cfg.get("max_request_bytes",2*1024*1024))<1:raise ValueError("invalid request size")
    for key,default in [("timeout_seconds",120),("queue_timeout_seconds",30)]:
        if float(cfg.get(key,default))<=0:raise ValueError("invalid timeout")
    profiles=cfg.get("model_profiles",{})
    if not isinstance(profiles,dict) or not set(profiles)<=set(routes):raise ValueError("Unknown profile model")
    for alias,profile in profiles.items():validate_profile(profile,set(routes[alias][0].endpoints))
    return banks,routes,paths,max_parallel

def create_app(cfg,transport=None):
    banks,routes,paths,max_parallel=check_config(cfg)
    auth_token=os.environ.get("KAIROS_GATEWAY_TOKEN")
    max_body=int(cfg.get("max_request_bytes",2*1024*1024))
    sem=asyncio.Semaphore(max_parallel)
    upstream_sems={k:asyncio.Semaphore(v.max_parallel) for k,v in banks.items()}
    queue_timeout=float(cfg.get("queue_timeout_seconds",30))
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(timeout=httpx.Timeout(float(cfg.get("timeout_seconds",120))),follow_redirects=False,trust_env=False,transport=transport) as client:
            app.state.client=client
            yield
    app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    def err(status,msg,path=""):
        if path.startswith("messages"):
            return JSONResponse({"type":"error","error":{"message":msg,"type":"api_error"}},status_code=status)
        return JSONResponse({"error":{"message":msg,"type":"kairos_gateway_error"}},status_code=status)
    def allowed(request):
        if not auth_token:return True
        return hmac.compare_digest(request.headers.get("authorization","").encode(),("Bearer "+auth_token).encode()) or hmac.compare_digest(request.headers.get("x-api-key","").encode(),auth_token.encode())
    @app.get("/health")
    async def health():return {"status":"ok","evaluation":"gateway only; no model attestation"}
    @app.get("/v1/models")
    async def models(request:Request):
        if not allowed(request):return err(401,"Unauthorized")
        return {"object":"list","data":[{"id":k,"object":"model","owned_by":"Walkowicz"} for k in routes]}
    @app.post("/v1/{path:path}")
    async def relay(path:str,request:Request):
        def fail(code,msg):return err(code,msg,path)
        if not allowed(request):return fail(401,"Unauthorized")
        if path not in paths:return fail(404,"Endpoint not enabled")
        body=bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body)>max_body:return fail(413,"Request exceeds configured limit")
        try:
            data=json.loads(body)
            if not isinstance(data,dict):raise ValueError()
        except (ValueError,UnicodeError):return fail(400,"Invalid JSON object")
        model=data.get("model")
        if not isinstance(model,str) or model not in routes:return fail(400,"Unknown model alias")
        backend,model_id=routes[model]
        if path not in backend.endpoints:return fail(400,"Endpoint not enabled for this upstream")
        if path in {"embeddings","messages/count_tokens"} and data.get("stream"):return fail(400,"Streaming unsupported on this endpoint")
        try:
            data=prepare_request(data,path,cfg.get("model_profiles",{}).get(model,{}))
        except ValueError as e:return fail(400,str(e))
        data["model"]=model_id
        ver=request.headers.get("anthropic-version")
        if ver and (not ver.isascii() or len(ver)>32):return fail(400,"Invalid protocol version")
        # Beta features require explicit implementation. Do not silently drop the header.
        if path.startswith("messages") and request.headers.get("anthropic-beta"):return fail(400,"Anthropic beta options not enabled")
        headers=backend.headers(path,data.get("stream"),ver)
        local_sem=upstream_sems[backend.name]
        acquired_local=False
        acquired_global=False
        response=None
        transferred=False
        try:
            async with asyncio.timeout(queue_timeout):
                await local_sem.acquire()
                acquired_local=True
                await sem.acquire()
                acquired_global=True
            upstream=app.state.client.build_request("POST",backend.base_url+"/"+path,headers=headers,json=data)
            response=await app.state.client.send(upstream,stream=True)
            if 300<=response.status_code<400:return fail(502,"Upstream redirect denied")
            media=response.headers.get("content-type","application/json")
            if response.is_success and "text/event-stream" in media:
                async def stream():
                    try:
                        async for chunk in response.aiter_bytes():yield chunk
                    finally:
                        try:await response.aclose()
                        finally:
                            sem.release()
                            local_sem.release()
                forwarded=StreamingResponse(stream(),status_code=response.status_code,media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})
                transferred=True
                return forwarded
            buf=bytearray()
            async for chunk in response.aiter_bytes():
                buf.extend(chunk)
                if len(buf)>MAX_RESPONSE:return fail(502,"Upstream response too large")
            if not response.is_success:return fail(response.status_code if 400<=response.status_code<500 else 502,"Upstream rejected request")
            if "json" not in media:return fail(502,"Unexpected upstream response content type")
            return Response(bytes(buf),status_code=response.status_code,media_type="application/json")
        except TimeoutError:return fail(429,"Inference queue busy")
        except httpx.TimeoutException:return fail(504,"Upstream timeout")
        except httpx.HTTPError:return fail(502,"Upstream unavailable")
        finally:
            if not transferred:
                try:
                    if response is not None:await response.aclose()
                finally:
                    if acquired_global:sem.release()
                    if acquired_local:local_sem.release()
    return app

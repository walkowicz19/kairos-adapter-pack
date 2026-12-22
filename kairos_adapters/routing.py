"""Deterministic model routing; upstream URLs and credentials are administrator-only."""
from dataclasses import dataclass
from urllib.parse import urlsplit
import re
import os
from .manifest import REPO

POST_PATHS={"chat/completions","responses","embeddings","messages","messages/count_tokens"}

def url(value):
    p=urlsplit(value)
    if p.scheme not in {"http","https"} or not p.hostname or p.username or p.password or p.query or p.fragment:
        raise ValueError("Invalid upstream URL")
    return value.rstrip("/")

@dataclass(frozen=True)
class Backend:
    name:str
    base_url:str
    token_env:str|None
    auth_style:str
    endpoints:frozenset
    max_parallel:int
    def headers(self,path,stream,version=None):
        h={"content-type":"application/json","accept":"text/event-stream" if stream else "application/json","accept-encoding":"identity"}
        token=os.environ.get(self.token_env) if self.token_env else None
        if token:
            h["x-api-key" if self.auth_style=="x-api-key" else "authorization"]=token if self.auth_style=="x-api-key" else "Bearer "+token
        if path.startswith("messages"):
            h["anthropic-version"]=version or "2023-06-01"
        return h

def _paths(value):
    if not isinstance(value,list) or not value or not set(value)<=POST_PATHS:raise ValueError("invalid endpoints")
    return frozenset(value)

def _parallel(n):
    if type(n) is not int or not 1<=n<=32:raise ValueError("max_parallel must be 1..32")
    return n

def compile_routes(cfg):
    """Supports legacy single URL and explicit multi-upstream maps.
    A model alias never becomes a URL or arbitrary provider name.
    """
    paths=_paths(cfg.get("endpoints",["chat/completions"]))
    maximum=_parallel(cfg.get("max_parallel",1))
    if "upstreams" in cfg:
        if "upstream" in cfg:raise ValueError("choose upstream or upstreams, not both")
        source=cfg["upstreams"]
    else:
        source={"default":{"base_url":cfg["upstream"],"token_env":"KAIROS_UPSTREAM_TOKEN","max_parallel":maximum}}
    if not isinstance(source,dict) or not source:raise ValueError("missing upstreams")
    banks={}
    for name,b in source.items():
        if not re.fullmatch(r"[a-zA-Z0-9_-]+",name) or not isinstance(b,dict):raise ValueError("invalid upstream")
        if set(b)-{"base_url","token_env","auth_style","endpoints","max_parallel"}:raise ValueError("Unknown upstream setting")
        auth=b.get("auth_style","bearer")
        if auth not in {"bearer","x-api-key"}:raise ValueError("invalid authentication style")
        env=b.get("token_env")
        if env is not None and (not isinstance(env,str) or not re.fullmatch(r"[A-Z_][A-Z0-9_]*",env)):raise ValueError("token_env must be an environment variable name")
        allowed=_paths(b.get("endpoints",list(paths)))
        if not allowed<=paths:raise ValueError("upstream endpoint not globally enabled")
        banks[name]=Backend(name,url(b["base_url"]),env,auth,allowed,_parallel(b.get("max_parallel",1)))
    aliases=cfg["models"]
    if not isinstance(aliases,dict) or not aliases:raise ValueError("models required")
    routes={}
    for alias,entry in aliases.items():
        if not isinstance(alias,str) or not REPO.fullmatch(alias):raise ValueError("model alias must be a Kairos repo ID")
        if isinstance(entry,str) and len(banks)==1:
            entry={"upstream":next(iter(banks)),"id":entry}
        if not isinstance(entry,dict) or set(entry)!={"upstream","id"} or entry["upstream"] not in banks or not isinstance(entry["id"],str) or not entry["id"].strip():raise ValueError("invalid model route")
        routes[alias]=(banks[entry["upstream"]],entry["id"])
    return banks,routes,paths,maximum

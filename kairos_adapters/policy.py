"""Explicit, deterministic request transformations. No inferred model capabilities."""
from copy import deepcopy

OPTIONAL_FIELDS={"reasoning_effort","verbosity","service_tier"}

def validate_profile(profile,enabled):
    if not isinstance(profile,dict):raise ValueError("Profile must be an object")
    allowed={"endpoints","developer_role_as_system","drop_optional_fields","max_output_tokens","allow_tools","max_input_chars"}
    if set(profile)-allowed:raise ValueError("Unknown profile option")
    endpoints=profile.get("endpoints",list(enabled))
    if not isinstance(endpoints,list) or not endpoints or not set(endpoints)<=enabled:raise ValueError("Profile endpoint not enabled")
    for key in ("developer_role_as_system","allow_tools"):
        if key in profile and type(profile[key]) is not bool:raise ValueError("Profile boolean required")
    drop=profile.get("drop_optional_fields",[])
    if not isinstance(drop,list) or not set(drop)<=OPTIONAL_FIELDS:raise ValueError("Only explicit optional fields can be dropped")
    max_tokens=profile.get("max_output_tokens")
    if max_tokens is not None and (type(max_tokens) is not int or max_tokens<1):raise ValueError("Invalid output token budget")
    max_chars=profile.get("max_input_chars")
    if max_chars is not None and (type(max_chars) is not int or max_chars<1):raise ValueError("Invalid input character budget")
    return profile

def prepare_request(data,endpoint,profile):
    """Return transformed copy. Never discard tools, tool results or user instructions."""
    if endpoint not in profile.get("endpoints",[endpoint]):raise ValueError("Endpoint not enabled for model")
    import json
    ceiling_chars=profile.get("max_input_chars")
    if ceiling_chars is not None and len(json.dumps(data,ensure_ascii=False))>ceiling_chars:raise ValueError("Request exceeds configured character budget (not a token count)")
    out=deepcopy(data)
    if profile.get("allow_tools") is False and (out.get("tools") or out.get("tool_choice") not in (None,"none")):
        raise ValueError("Tools disabled for this model profile")
    ceiling=profile.get("max_output_tokens")
    if ceiling is not None and endpoint not in {"embeddings","messages/count_tokens"}:
        keys=("max_output_tokens",) if endpoint=="responses" else ("max_tokens",) if endpoint=="messages" else ("max_tokens","max_completion_tokens")
        supplied=[out[k] for k in keys if k in out]
        if any(type(v) is not int or v<1 or v>ceiling for v in supplied):
            raise ValueError("Requested output exceeds model profile or is invalid")
        if not supplied:out[keys[0]]=ceiling
    for k in profile.get("drop_optional_fields",[]):out.pop(k,None)
    if endpoint=="chat/completions" and profile.get("developer_role_as_system"):
        if not isinstance(out.get("messages"),list):raise ValueError("messages required")
        for m in out["messages"]:
            if not isinstance(m,dict):raise ValueError("Invalid message")
            if m.get("role")=="developer":m["role"]="system"
    return out

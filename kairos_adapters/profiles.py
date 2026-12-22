"""Generate reviewed, non-destructive harness configuration profiles."""
from pathlib import Path
from urllib.parse import urlsplit
import shlex
import json
from .manifest import get_manifest,write_json

HARnesses=("pi","agensh","opencode","cline","roo-code","openhands","aider","codex","claude-code","generic")
PROTOCOLS={"pi":"chat/completions","agensh":"responses","opencode":"chat/completions","cline":"chat/completions","roo-code":"chat/completions","openhands":"chat/completions","aider":"chat/completions","codex":"responses","claude-code":"messages","generic":"chat/completions"}
SOURCES={
 "agensh":"https://github.com/microsoft/Agensh/blob/main/REPRODUCE.md",
 "pi":"https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/models.md",
 "opencode":"https://opencode.ai/docs/providers",
 "cline":"https://docs.cline.bot/provider-config/other-30-plus-providers",
 "roo-code":"https://roocodeinc.github.io/Roo-Code/providers/openai-compatible/",
 "openhands":"https://docs.openhands.dev/",
 "aider":"https://aider.chat/docs/llms/openai-compat.html",
 "codex":"https://developers.openai.com/codex/config-reference",
 "claude-code":"https://code.claude.com/docs/en/llm-gateway"
}

def setup(root,repo,harness,url,out,context,tools=False):
    if harness not in PROTOCOLS:raise ValueError("unknown harness")
    m=get_manifest(root,repo)
    if m["model_kind"] not in {"chat","multimodal"} or m["capabilities"]["text_generation"]["status"]!="declared":
        raise ValueError("Not a declared chat model; auxiliary models require their own interface")
    if type(context) is not int or context<512:raise ValueError("Supply a tested context limit")
    known=m["constraints"]["max_context_tokens"]
    if known and context>known:raise ValueError("Context exceeds manifest")
    p=urlsplit(url)
    if p.scheme not in {"http","https"} or not p.hostname or p.username or p.password or p.query or p.fragment:raise ValueError("Invalid gateway URL")
    url=url.rstrip("/").removesuffix("/v1")
    base=url+"/v1"
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    endpoint=PROTOCOLS[harness];max_out=min(2048,context//4)
    payload=None;content=None
    if harness=="pi":
        filename="models.json"
        payload={"providers":{"kairos":{"baseUrl":base,"api":"openai-completions","apiKey":"kairos-local","models":[{"id":repo,"name":repo.split("/")[-1],"contextWindow":context,"maxTokens":max_out,"reasoning":False,"input":["text"]}]}}}
    elif harness=="agensh":
        filename="agensh.env.example"
        values={"AGENT_HARNESS":"pi","LLM_UPSTREAM":url,"LLM_UPSTREAM_TOKEN":"REPLACE_IF_GATEWAY_AUTH_ENABLED","LLM_MODEL":repo,"PROMPT_TOKENS":str(context),"WORKERS":"1","HOURS":"1"}
        content="# Native Responses required; verify against pinned Agensh revision.\n"+"\n".join("export "+k+"="+shlex.quote(v) for k,v in values.items())+"\n"
    elif harness=="opencode":
        filename="opencode.json"
        payload={"$schema":"https://opencode.ai/config.json","model":"kairos/custom","providers":{"kairos":{"name":"Kairos local","env":["KAIROS_GATEWAY_TOKEN"],"package":"@opencode/ai/providers/openai-compatible","settings":{"baseURL":base},"models":{"custom":{"name":repo,"modelID":repo,"capabilities":{"tools":tools,"input":["text"],"output":["text"]},"limit":{"context":context,"output":max_out}}}}}}
    elif harness in {"cline","roo-code","generic","openhands"}:
        filename=harness+"-setup.md"
        name="openai/"+repo if harness=="openhands" else repo
        content=f"# {harness} — manual provider setup\n\nSelect an OpenAI-compatible provider (or custom model in OpenHands), where supported by your installed version.\n\n- Base URL: {base}\n- Model ID: {name}\n- Gateway API key: set KAIROS_GATEWAY_TOKEN locally if required, otherwise use a local placeholder if the client requires it.\n- Context: {context} (user supplied; verify runtime limit)\n- Output: {max_out}\n- Tools: {'user-enabled; requires real probe' if tools else 'not certified; run tool probe before use'}\n\nDo not overwrite existing provider settings. This is an instruction profile, not an imported settings file. Ensure the gateway is reachable from the client or its container.\n"
    elif harness=="aider":
        filename="aider.env.example"
        content="# Review and source in a local shell before running Aider.\nexport OPENAI_API_BASE="+shlex.quote(base)+"\nexport OPENAI_API_KEY=REPLACE_WITH_GATEWAY_TOKEN_OR_LOCAL_PLACEHOLDER\n# Run: aider --model "+shlex.quote("openai/"+repo)+"\n"
    elif harness=="codex":
        filename="config.toml"
        content=f'# Merge reviewed settings with local Codex configuration. Native Responses required.\nmodel = {json.dumps(repo)}\nmodel_provider = "kairos"\n\n[model_providers.kairos]\nname = "Kairos local"\nbase_url = {json.dumps(base)}\nwire_api = "responses"\nsupports_websockets = false\nenv_key = "KAIROS_GATEWAY_TOKEN"\n'
    elif harness=="claude-code":
        filename="claude.env.example"
        content="# Native Anthropic Messages required. Set the token locally; do not store secrets here.\nexport ANTHROPIC_BASE_URL="+shlex.quote(url)+"\nexport ANTHROPIC_AUTH_TOKEN=REPLACE_WITH_GATEWAY_TOKEN\nexport ANTHROPIC_MODEL="+shlex.quote(repo)+"\n# Verify the installed Claude Code version allows this gateway; no API conversion is performed.\n"
    target=out/filename
    if target.exists():raise FileExistsError(target)
    if payload is not None:write_json(target,payload)
    else:target.write_text(content,encoding="utf-8")
    return {"file":str(target),"status":"generated_not_certified","required_endpoint":endpoint,"tool_calling":m["capabilities"]["tool_calling"]["status"],"adapter_only":not any(a["role"]=="weights" for a in m["artifacts"]),"source":SOURCES.get(harness),"note":"Runtime must already load the correct checkpoint/base. Run endpoint and tool probes; no harness certification."}

def effective_profile(m,endpoints):
    kind=m["model_kind"];paths=set(endpoints)
    if kind in ("chat","multimodal"):
        eligible=sorted(paths&{"chat/completions","responses","messages","messages/count_tokens"})
    elif kind=="embedding":eligible=sorted(paths&{"embeddings"})
    else:eligible=[]
    return {"repo_id":m["repo_id"],"candidate_endpoints":eligible,"requires_runtime_probe":True,"adapter_only":not any(a["role"]=="weights" for a in m["artifacts"]),"status":"candidate" if eligible else "unsupported_by_gateway"}

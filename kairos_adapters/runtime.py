"""Runtime presets and capability-driven config generation; model loading remains external."""
from pathlib import Path
import httpx
from .manifest import get_manifest,write_json
from .profiles import effective_profile
from .routing import url,compile_routes
from .gateway import check_config

RUNTIMES={
 "llama-cpp":{"default":"http://127.0.0.1:8080/v1","note":"GGUF; model architecture and endpoints must be tested"},
 "ollama":{"default":"http://127.0.0.1:11434/v1","note":"Model must already be registered with the runtime"},
 "mlx":{"default":"http://127.0.0.1:8080/v1","note":"Apple Silicon; actual port depends on launch settings"},
 "vllm":{"default":"http://127.0.0.1:8000/v1","note":"Model architecture and serving options must be supported"},
 "openai-compatible":{"default":None,"note":"Supply an explicit compatible API base URL"},
 "sytra-studio":{"default":None,"note":"Supply the actual inference endpoint, if exposed"}
}

def inspect_runtime(kind,base=None,token=None):
    base=url(base or RUNTIMES[kind]["default"] or "")
    headers={"Authorization":"Bearer "+token} if token else {}
    try:
        with httpx.Client(timeout=5,follow_redirects=False,trust_env=False) as c:
            r=c.get(base+"/models",headers=headers);r.raise_for_status();payload=r.json()
            names=[x["id"] for x in payload["data"] if isinstance(x,dict) and isinstance(x.get("id"),str)]
            return {"runtime":kind,"reachable":True,"model_ids":names,"status":"list_only_not_certified"}
    except (httpx.HTTPError,ValueError,KeyError,TypeError) as e:
        return {"runtime":kind,"reachable":False,"error_type":type(e).__name__,"status":"not_verified"}

def configure(root,repo,runtime,model_id,base,endpoints,output,max_out=2048,context_chars=None):
    m=get_manifest(root,repo)
    profile=effective_profile(m,endpoints)
    if sorted(endpoints)!=profile["candidate_endpoints"]:
        raise ValueError("Requested endpoint does not match declared model kind")
    base=url(base or RUNTIMES[runtime]["default"] or "")
    cfg={"upstream":base,"models":{repo:model_id},"endpoints":endpoints,"max_parallel":1,
         "model_profiles":{repo:{"endpoints":endpoints,"max_output_tokens":max_out}}}
    if context_chars:cfg["model_profiles"][repo]["max_input_chars"]=context_chars
    check_config(cfg)
    path=Path(output)
    if path.exists():raise FileExistsError(path)
    write_json(path,cfg)
    return {"file":str(path),"status":"generated_not_certified","runtime":runtime,"adapter_only":profile["adapter_only"],"note":RUNTIMES[runtime]["note"]}

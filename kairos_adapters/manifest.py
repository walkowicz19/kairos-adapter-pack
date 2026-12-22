"""Compile metadata only; never infer tested capabilities from model names."""
import json
import re
from importlib.resources import files
from pathlib import Path, PurePosixPath
from jsonschema import Draft202012Validator, ValidationError

REPO = re.compile(r"Walkowicz/kairos-[A-Za-z0-9_.-]+\Z")
CAPS = ("text_generation","tool_calling","structured_output","reasoning","vision","embeddings","reranking","classification")
SCHEMA = json.loads(files("kairos_adapters").joinpath("manifest.schema.json").read_text())

def canonical(data):
    return json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"

def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def write_json(path,data):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(canonical(data),encoding="utf-8")

def validate(manifest):
    Draft202012Validator(SCHEMA).validate(manifest)
    seen=set()
    for a in manifest["artifacts"]:
        p=PurePosixPath(a["path"])
        if p.is_absolute() or ".." in p.parts or "\\" in a["path"] or a["path"] in seen:
            raise ValueError("unsafe or duplicate artifact path")
        seen.add(a["path"])
    return manifest

def artifact(file):
    path=file["path"]
    name=PurePosixPath(path).name.lower()
    fmt=PurePosixPath(path).suffix.lower().lstrip(".")
    if fmt not in ("gguf","safetensors","onnx","bin","pt"):
        return None
    role=("projector" if "mmproj" in name else "adapter" if "adapter" in name or "lora" in name else "auxiliary" if "optimizer" in name or "training_args" in name else "weights")
    q=re.search(r"(?:^|[. _-])((?:UD-)?(?:IQ|Q)[0-9]+(?:_[A-Z0-9]+)*|BF16|F16|F32)(?:[. _-]|$)",PurePosixPath(path).name,re.I)
    return {"path":path,"format":fmt,"role":role,"size_bytes":file.get("size"),"oid":file.get("oid"),"quantization":q.group(1).upper() if q else None}

def compile_manifest(entry):
    m=entry["model"]
    repo=m["id"]
    if not REPO.fullmatch(repo) or m.get("visibility")!="public" or not entry.get("complete"):
        raise ValueError("ineligible repository or incomplete tree")
    tags=set(m.get("tags") or [])
    task=m.get("pipelineTag")
    kind={"text-generation":"chat","image-text-to-text":"multimodal","text-classification":"classifier","feature-extraction":"feature-extraction","sentence-similarity":"embedding","fill-mask":"auxiliary"}.get(task,"unknown")
    if "decision-model" in tags and kind=="feature-extraction":
        kind="auxiliary"
    cap={k:{"status":"unknown"} for k in CAPS}
    def declare(key,why):
        cap[key]={"status":"declared","evidence":why}
    if kind in {"chat","multimodal"}:declare("text_generation","HF pipeline_tag")
    if kind=="multimodal":declare("vision","HF pipeline_tag")
    if kind=="classifier":declare("classification","HF pipeline_tag")
    if kind=="embedding":declare("embeddings","HF pipeline_tag")
    if "tool-calling" in tags:declare("tool_calling","HF model tag; untested")
    if "reasoning" in tags:declare("reasoning","HF model tag; untested")
    config=m.get("config") or {}
    artifacts=sorted(filter(None,(artifact(f) for f in entry["files"])),key=lambda a:a["path"])
    version_match=re.search(r"(?:^|-)([0-9]+\.[0-9]+(?:\.[0-9]+)?)(?:-|$)",repo.split("/",1)[1])
    manifest={"schema_version":"1.0.0","repo_id":repo,"model_version":version_match.group(1) if version_match else None,"model_kind":kind,"architecture":config.get("model_type"),"artifacts":artifacts,"capabilities":cap,"constraints":{"max_context_tokens":None,"max_output_tokens":None,"languages":sorted(tags.intersection({"en","pt","pt-br"}))},"provenance":{"source_revision":m["sha"],"generator":"kairos-adapter-pack/0.1.0","pipeline_tag":task,"evidence":["Hugging Face repository metadata and complete file tree at source revision; inference not tested"]},"extensions":{"decision_model_tag": "decision-model" in tags, "artifact_roles_basis":"filename heuristic; inspect artifacts before loading", "base_models":sorted(t.removeprefix("base_model:") for t in tags if t.startswith("base_model:") and t.count(":")==1)}}
    return validate(manifest)

def compile_registry(entries,root):
    root=Path(root)
    rows=[]
    for entry in entries:
        try:
            m=compile_manifest(entry)
            rel=Path("models")/m["repo_id"]/"kairos.json"
            write_json(root/rel,m)
            rows.append({"repo_id":m["repo_id"],"manifest":rel.as_posix(),"status":"metadata_only"})
        except (ValueError,KeyError,ValidationError) as err:
            rows.append({"repo_id":entry.get("model",{}).get("id"),"status":"pending","error":str(err)})
    write_json(root/"catalog.json",{"schema_version":"1.0.0","models":rows})
    return rows

def get_manifest(root,repo_id):
    if not REPO.fullmatch(repo_id):
        raise ValueError("invalid model repo ID")
    return validate(read_json(Path(root)/"models"/repo_id/"kairos.json"))

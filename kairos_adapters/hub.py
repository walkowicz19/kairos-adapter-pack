"""Read-only inventory and explicitly approved writes via huggingface_hub."""
import hashlib
import copy
from pathlib import Path
from .manifest import REPO, canonical, validate, read_json, write_json

def digest(m):
    return hashlib.sha256(canonical(m).encode()).hexdigest()

def equivalent(a,b):
    """An unchanged manifest does not need a commit merely because the HF head moved."""
    if not isinstance(a,dict) or not isinstance(b,dict):
        return False
    try:
        a=copy.deepcopy(validate(a)); b=copy.deepcopy(validate(b))
        for obj in (a,b):
            obj["provenance"].pop("source_revision",None)
        return canonical(a)==canonical(b)
    except Exception:
        return False

def inventory(api):
    results=[]
    for item in api.list_models(author="Walkowicz", search="kairos"):
        if not REPO.fullmatch(item.id):continue
        m=api.model_info(item.id, files_metadata=True)
        if m.private:continue
        cfg=getattr(m,"config",None) or {}
        if not isinstance(cfg,dict):cfg={}
        fs=[{"path":s.rfilename,"size":s.size,"oid":getattr(s,"blob_id",None)} for s in m.siblings or []]
        results.append({"model":{"id":m.id,"sha":m.sha,"visibility":"public","pipelineTag":m.pipeline_tag,"tags":m.tags or [],"config":cfg},"files":fs,"complete":True})
    return results

def manifests(root):
    for p in sorted(Path(root).glob("models/Walkowicz/kairos-*/kairos.json")):
        m=validate(read_json(p))
        if p.parent.name!=m["repo_id"].split("/")[-1]:raise ValueError("manifest/path identity mismatch")
        yield m

def existing(api,repo,head):
    from huggingface_hub import hf_hub_download
    if not api.file_exists(repo,filename="kairos.json",revision=head,repo_type="model"):
        return None
    path=hf_hub_download(repo,filename="kairos.json",revision=head,token=api.token,repo_type="model")
    return read_json(path)

def make_plan(api,root,replace_managed=False,reader=existing):
    actions=[]
    for manifest in manifests(root):
        repo=manifest["repo_id"]
        info=api.model_info(repo)
        if info.private or not info.sha:raise ValueError("private or missing head: "+repo)
        prev=reader(api,repo,info.sha)
        if prev is not None and equivalent(prev,manifest):
            status="unchanged"
        elif info.sha!=manifest["provenance"]["source_revision"]:
            status="stale_source"
        elif prev is None:
            status="create"
        elif replace_managed and isinstance(prev,dict) and prev.get("provenance",{}).get("generator")=="kairos-adapter-pack/0.1.0":
            status="replace"
        else:
            status="manual_review"
        actions.append({"repo_id":repo,"expected_head":info.sha,"status":status,"manifest_sha256":digest(manifest),"previous_sha256":digest(prev) if prev is not None else None})
    return {"version":1,"replace_managed":replace_managed,"actions":actions}

def snapshot_plan(root, snapshot):
    """Offline review plan. Never authorizes overwriting an existing remote file.
    Apply rechecks exact HEAD, previous state and manifest hashes online.
    """
    index={e["model"]["id"]:e for e in snapshot}
    actions=[]
    for m in manifests(root):
        repo=m["repo_id"]
        e=index.get(repo)
        if not e or not e.get("complete") or e["model"].get("visibility")!="public":
            status="incomplete_snapshot"; head=None
        else:
            head=e["model"]["sha"]
            if head!=m["provenance"]["source_revision"]:status="stale_source"
            elif any(f["path"]=="kairos.json" for f in e["files"]):status="manual_review"
            else:status="create"
        actions.append({"repo_id":repo,"expected_head":head,"status":status,
                        "manifest_sha256":digest(m),"previous_sha256":None})
    return {"version":1,"replace_managed":False,"source":"offline public inventory","actions":actions}

def publish(api,root,plan,apply=False,reader=existing):
    if plan.get("version")!=1:raise ValueError("invalid plan")
    lookup={m["repo_id"]:m for m in manifests(root)}
    results=[]
    seen=set()
    # Refuse a malformed/tampered plan as a whole before any network write.
    for action in plan["actions"]:
        repo=action["repo_id"]
        if repo in seen or not REPO.fullmatch(repo) or repo not in lookup:raise ValueError("invalid or duplicate target")
        seen.add(repo)
        if digest(lookup[repo])!=action["manifest_sha256"]:raise ValueError("manifest modified after review")
        if action["status"]=="replace" and not plan.get("replace_managed"):raise ValueError("replacement not approved")
        if action["status"] not in {"create","replace","unchanged","stale_source","manual_review","incomplete_snapshot"}:
            raise ValueError("unknown plan status")
    for action in plan["actions"]:
        repo=action["repo_id"]
        m=lookup[repo]
        status=action["status"]
        if status not in {"create","replace"}:
            results.append({"repo_id":repo,"status":status});continue
        if not apply:
            results.append({"repo_id":repo,"status":"would_"+status});continue
        try:
            info=api.model_info(repo)
            if info.private:raise ValueError("private repo")
            old=reader(api,repo,info.sha)
            if old is not None and equivalent(old,m):
                results.append({"repo_id":repo,"status":"unchanged"});continue
            if info.sha!=action["expected_head"] or info.sha!=m["provenance"]["source_revision"]:
                raise ValueError("head changed; re-inventory and review")
            if (digest(old) if old is not None else None)!=action["previous_sha256"]:raise ValueError("previous manifest changed")
            if status=="create" and old is not None:raise ValueError("already exists")
            if status=="replace" and (not isinstance(old,dict) or old.get("provenance",{}).get("generator")!="kairos-adapter-pack/0.1.0"):raise ValueError("not managed")
            commit=api.upload_file(repo_id=repo,repo_type="model",path_or_fileobj=canonical(m).encode(),path_in_repo="kairos.json",revision="main",parent_commit=info.sha,commit_message="Add validated Kairos Adapter Pack manifest")
            head=api.model_info(repo).sha
            if canonical(reader(api,repo,head))!=canonical(m):raise ValueError("verification failed; reconcile before retry")
            results.append({"repo_id":repo,"status":"published","revision":head})
        except Exception as e:
            results.append({"repo_id":repo,"status":"failed","error_type":type(e).__name__})
    return results

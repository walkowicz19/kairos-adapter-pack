"""Run a bounded local evaluation report across configured routes.
No model downloads or external tool execution. Results are smoke-test evidence, not benchmark rankings.
"""
from datetime import datetime,timezone
from statistics import median
from .routing import compile_routes
from .probe import probe,probe_tools
from .doctor import doctor
from .manifest import get_manifest

def run_suite(config,root,base,tools=False,repeats=1):
    if type(repeats) is not int or not 1<=repeats<=5:raise ValueError("repeats must be 1..5")
    _,routes,_,_=compile_routes(config)
    report={"timestamp":datetime.now(timezone.utc).isoformat(),"scope":"local endpoint smoke and synthetic tools only; no harness or benchmark certification","host_before":doctor(),"results":[]}
    for alias,(backend,_) in routes.items():
        m=get_manifest(root,alias)
        modern=config.get("model_profiles",{}).get(alias,{})
        paths=set(modern.get("endpoints",backend.endpoints)) & set(backend.endpoints) - {"messages/count_tokens"}
        for endpoint in sorted(paths):
            is_chat=endpoint!="embeddings"
            if (is_chat and m["model_kind"] not in {"chat","multimodal"}) or (not is_chat and m["model_kind"]!="embedding"):
                report["results"].append({"model":alias,"endpoint":endpoint,"status":"skipped_model_kind"})
                continue
            runs=[probe(base,alias,endpoint) for _ in range(repeats)]
            group={"model":alias,"endpoint":endpoint,"manifest_source_revision":m["provenance"]["source_revision"],"runtime":backend.name,"runs":runs,"status":"passed" if all(x["status"]=="passed" for x in runs) else "failed","median_latency_ms":median(x["latency_ms"] for x in runs)}
            if tools and is_chat and modern.get("allow_tools") is not False:
                group["tool_probe"]=probe_tools(base,alias,endpoint)
                if group["tool_probe"]["status"]!="passed":group["status"]="failed"
            report["results"].append(group)
    report["host_after"]=doctor()
    report["note"]="Host memory samples are not peak measurements. Runtime model aliases are user-configured; artifact identity was not independently verified."
    return report

import argparse
import sys
from pathlib import Path
import os
from .manifest import canonical,compile_registry,get_manifest,read_json,write_json
from .hub import inventory,make_plan,publish,manifests,snapshot_plan
from .profiles import setup,effective_profile,HARnesses
from .runtime import RUNTIMES,configure,inspect_runtime
from .probe import probe,probe_tools

def hf():
    try:
        from huggingface_hub import HfApi
    except ImportError:
        raise RuntimeError("Install optional HF support: pip install -e '.[hf]'")
    return HfApi(token=os.environ.get("HF_TOKEN"))

def main(argv=None):
    p=argparse.ArgumentParser(prog="kairos-adapters",description="Kairos Adapter Pack — experimental MVP")
    p.add_argument("--registry",default="registry")
    sub=p.add_subparsers(dest="command",required=True)
    d=sub.add_parser("discover");d.add_argument("--snapshot",required=True)
    g=sub.add_parser("generate");g.add_argument("--snapshot",required=True)
    sub.add_parser("validate")
    sub.add_parser("list")
    sub.add_parser("doctor")
    i=sub.add_parser("inspect");i.add_argument("--model",required=True);i.add_argument("--endpoints",nargs="+",default=["chat/completions"])
    pl=sub.add_parser("plan");pl.add_argument("--output",required=True);pl.add_argument("--replace-managed",action="store_true");pl.add_argument("--snapshot")
    pub=sub.add_parser("publish");pub.add_argument("--plan",required=True);pub.add_argument("--apply",action="store_true");pub.add_argument("--report",default="publish-report.json")
    s=sub.add_parser("setup");s.add_argument("--harness",choices=HARnesses,required=True);s.add_argument("--model",required=True);s.add_argument("--gateway",default="http://127.0.0.1:8765");s.add_argument("--context",type=int,required=True);s.add_argument("--output",required=True);s.add_argument("--tools",action="store_true")
    v=sub.add_parser("serve");v.add_argument("--config",required=True);v.add_argument("--host",default="127.0.0.1");v.add_argument("--port",type=int,default=8765)
    t=sub.add_parser("test");t.add_argument("--gateway",default="http://127.0.0.1:8765");t.add_argument("--model",required=True);t.add_argument("--endpoint",choices=["chat/completions","responses","embeddings","messages"],default="chat/completions");t.add_argument("--report");t.add_argument("--tools",action="store_true")
    c=sub.add_parser("configure");c.add_argument("--model",required=True);c.add_argument("--runtime",choices=RUNTIMES,required=True);c.add_argument("--runtime-id",required=True);c.add_argument("--base");c.add_argument("--endpoints",nargs="+",default=["chat/completions"]);c.add_argument("--output",required=True);c.add_argument("--max-output",type=int,default=2048);c.add_argument("--max-input-chars",type=int)
    d=sub.add_parser("runtime");d.add_argument("--kind",choices=RUNTIMES,required=True);d.add_argument("--base")
    sub.add_parser("harnesses")
    su=sub.add_parser("suite");su.add_argument("--config",required=True);su.add_argument("--gateway",default="http://127.0.0.1:8765");su.add_argument("--tools",action="store_true");su.add_argument("--repeats",type=int,default=1);su.add_argument("--report",required=True)
    a=p.parse_args(argv)
    try:
        if a.command=="discover":
            data=inventory(hf());write_json(a.snapshot,data);result={"public_repos":len(data),"snapshot":a.snapshot}
        elif a.command=="generate":result={"models":compile_registry(read_json(a.snapshot),a.registry)}
        elif a.command in {"validate","list"}:
            ms=list(manifests(a.registry))
            if not ms:raise ValueError("Registry empty")
            result={"count":len(ms),"models":[{"repo":m["repo_id"],"kind":m["model_kind"],"status":"metadata_only"} for m in ms]}
        elif a.command=="doctor":
            from .doctor import doctor
            result=doctor()
        elif a.command=="inspect":result=effective_profile(get_manifest(a.registry,a.model),a.endpoints)
        elif a.command=="plan":
            if a.snapshot and a.replace_managed:raise ValueError("Offline plan cannot approve replacement")
            result=snapshot_plan(a.registry,read_json(a.snapshot)) if a.snapshot else make_plan(hf(),a.registry,a.replace_managed)
            write_json(a.output,result)
        elif a.command=="publish":
            result=publish(hf() if a.apply else None,a.registry,read_json(a.plan),apply=a.apply)
            write_json(a.report,result)
        elif a.command=="setup":result=setup(a.registry,a.model,a.harness,a.gateway,a.output,a.context,a.tools)
        elif a.command=="harnesses":
            from .profiles import PROTOCOLS
            result={"profiles":[{"name":k,"endpoint":v,"status":"generated_not_certified"} for k,v in PROTOCOLS.items()]}
        elif a.command=="configure":result=configure(a.registry,a.model,a.runtime,a.runtime_id,a.base,a.endpoints,a.output,a.max_output,a.max_input_chars)
        elif a.command=="runtime":result=inspect_runtime(a.kind,a.base,os.environ.get("KAIROS_UPSTREAM_TOKEN"))
        elif a.command=="suite":
            from .suite import run_suite
            result=run_suite(read_json(a.config),a.registry,a.gateway,a.tools,a.repeats)
            write_json(a.report,result)
        elif a.command=="serve":
            if a.host not in {"127.0.0.1","::1","localhost"} and not os.environ.get("KAIROS_GATEWAY_TOKEN"):raise ValueError("Non-loopback binding requires KAIROS_GATEWAY_TOKEN")
            from .gateway import create_app
            import uvicorn
            uvicorn.run(create_app(read_json(a.config)),host=a.host,port=a.port,access_log=False)
            return 0
        elif a.command=="test":
            result=(probe_tools if a.tools else probe)(a.gateway,a.model,a.endpoint)
            if a.report:write_json(a.report,result)
        print(canonical(result))
        if a.command=="test" and result["status"]!="passed":return 1
        if a.command=="suite" and any(x["status"]=="failed" for x in result["results"]):return 1
        if a.command=="publish" and any(x["status"]=="failed" for x in result):return 1
        return 0
    except Exception as e:
        # Do not print HTTP errors that may include sensitive URLs or credentials.
        print("Error: "+(str(e) if isinstance(e,(ValueError,RuntimeError,FileNotFoundError,FileExistsError)) else type(e).__name__),file=sys.stderr)
        return 1

if __name__=="__main__":raise SystemExit(main())

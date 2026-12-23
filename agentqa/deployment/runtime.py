"""Read-only staging dashboard on an inherited loopback listener.

Only the rehearsal harness launches this process from a locally verified export.
Health readiness is intentionally distinct from process liveness.
"""
import argparse,json,re,socket,tempfile,sys
from importlib import metadata
from pathlib import Path
from fastapi import Request
from fastapi.responses import JSONResponse
from .. import __version__
from ..release.manager import EVIDENCE_ROOT,candidate_for,verified_report,META,APPROVAL
from ..release.inventory import ROOT,read_object,unseal
from ..qa.evidence import digest
from ..security.boundary import deny

CONFIG_KEYS={"format","run_id","slot","candidate_id","version","accept_traffic"}
def config_for(run_id,slot,candidate,accept=True):
    return {"format":"agentqa-staging-v1","run_id":run_id,"slot":slot,"candidate_id":candidate["candidate_id"],
            "version":candidate["version"],"accept_traffic":accept}

def validate_config(raw,expected):
    if not isinstance(raw,dict) or set(raw)!=CONFIG_KEYS or type(raw["accept_traffic"]) is not bool:
        raise ValueError("Invalid configuration schema")
    if any(raw[k]!=expected[k] for k in CONFIG_KEYS-{"accept_traffic"}):
        raise ValueError("Staging configuration identity mismatch")
    if raw["slot"] not in ("blue","green") or not re.fullmatch(r"DR-[a-f0-9]{32}",raw["run_id"]):
        raise ValueError("Invalid slot or run identity")
    return raw

def readiness(path,expected):
    try:
        p=Path(path)
        if p.is_symlink() or p.stat().st_size>4096:raise ValueError("Invalid configuration file")
        c=validate_config(json.loads(p.read_text()),expected)
        return (200,"READY","All staging checks passed") if c["accept_traffic"] else (503,"NOT_READY","Config readiness disabled")
    except (OSError,ValueError,TypeError,KeyError):
        return 503,"NOT_READY","Configuration invalid or unavailable"

def environment_facts(root=ROOT):
    if not (3,12)<=sys.version_info[:2]<(3,15):raise ValueError("Unsupported Python runtime")
    deps={}
    for line in (Path(root)/"requirements.txt").read_text().splitlines():
        line=line.strip()
        if not line or line.startswith("#"):continue
        name,pin=line.split("==")
        current=metadata.version(name)
        if current!=pin:raise ValueError("Pinned dependency mismatch: "+name)
        deps[name]=current
    if not deps:raise ValueError("Missing direct dependency roster")
    return {"python":sys.version.split()[0],"direct_dependencies":deps}

def attach_health(app,config_path,expected,source_hash,environment=None):
    @app.middleware("http")
    async def staging_read_only(request:Request,call_next):
        # The staging HTTP service never executes mutations, even if a
        # caller supplies the regular dashboard's same-origin header.
        if request.method not in ("GET","HEAD"):return deny("Staging read-only")
        return await call_next(request)
    def identity():
        return {"slot":expected["slot"],"run_id":expected["run_id"],"candidate_id":expected["candidate_id"],
                "version":expected["version"],"source_hash":source_hash,"environment":environment or {}}
    @app.get("/health/live")
    def live():return {"status":"LIVE",**identity()}
    @app.get("/health/ready")
    def ready():
        code,status,reason=readiness(config_path,expected)
        return JSONResponse({"status":status,"reason":reason,**identity()},status_code=code)
    return app

def load_release(root=ROOT):
    root=Path(root)
    c=unseal(read_object(root/META));a=unseal(read_object(root/APPROVAL))
    if c!=candidate_for(verified_report(root/EVIDENCE_ROOT)) or a["candidate_hash"]!=digest(c) or a["candidate_id"]!=c["candidate_id"]:
        raise ValueError("Runtime bundle or approval binding mismatch")
    return c

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fd",type=int,required=True);p.add_argument("--config",type=Path,required=True)
    p.add_argument("--workspace",type=Path,required=True);p.add_argument("--run-id",required=True)
    p.add_argument("--slot",choices=("blue","green"),required=True)
    a=p.parse_args()
    # The socket is pre-bound and listening, not a requested external interface.
    with socket.fromfd(a.fd,socket.AF_INET,socket.SOCK_STREAM) as s:
        if s.getsockname()[0]!="127.0.0.1":raise ValueError("Only loopback staging permitted")
    c=load_release();expected=config_for(a.run_id,a.slot,c)
    if readiness(a.config,expected)[0]!=200 or c["version"]!=__version__:raise ValueError("Startup config not ready")
    workspace=a.workspace.resolve();workspace.mkdir(parents=True,exist_ok=False)
    with tempfile.NamedTemporaryFile(dir=workspace) as f:f.write(b"workspace probe");f.flush()
    from ..dashboard.app import create_dashboard
    app=create_dashboard(workspace,ROOT/"reports")
    attach_health(app,a.config,expected,c["source_hash"],environment_facts())
    import uvicorn
    config=uvicorn.Config(app,host="127.0.0.1",port=0,proxy_headers=False,access_log=False,log_level="warning")
    with socket.socket(fileno=a.fd) as listener:
        uvicorn.Server(config).run(sockets=[listener])
if __name__=="__main__":main()

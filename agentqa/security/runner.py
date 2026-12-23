"""Run only harmless, known defensive fixtures on an exact local approved export."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile,ZipInfo
import json,shutil,time
from fastapi.testclient import TestClient
from ..deployment.runner import Slot,verify_export
from ..deployment.runtime import environment_facts
from ..release.manager import verify_bundle,add_member
from ..dashboard.jobs import now
from .boundary import HEADERS
from .scan import scan_bytes,require_clean,CHUNK
from .checks import expected_checks,score,policy_hash,verify_record

def canaries():
    # Intentionally invalid synthetic credentials; no real values or services.
    return {"private_key_canary":b"-----BEGIN "+b"PRIVATE KEY-----",
            "aws_canary":b"AK"+b"IA"+b"Z"*16,
            "github_canary":b"gh"+b"p_"+b"Z"*36,
            "github_fine_grained_canary":b"github_"+b"pat_"+b"Z"*82,
            "api_key_canary":b"s"+b"k-"+b"Z"*48}

def rejection(fn):
    try:fn()
    except (ValueError,KeyError,OSError):return True
    return False

def archive_fixture(path,kind):
    with ZipFile(path,"w") as z:
        if kind=="unsafe":
            # Only creates an inert ZIP member. Never extracts it.
            z.writestr("../fixture.txt",b"synthetic")
        elif kind=="collision":
            add_member(z,"Fixture.txt",b"synthetic");add_member(z,"fixture.txt",b"synthetic")
        else:
            zi=ZipInfo("fixture-link");zi.create_system=3;zi.external_attr=(0o120777<<16)
            z.writestr(zi,b"fixture.txt")
    return rejection(lambda:verify_bundle(path))

def run_security(path,candidate,approval,sha,run_id):
    started=now();tick=time.monotonic();slot=None;error=None;deps=None;observations=[]
    expected=expected_checks(candidate["candidate_id"],sha)
    def check(k,value):
        observations.append({"id":k,"observed":value})
        if value!=expected[k]:raise RuntimeError("Defensive control mismatch: "+k)
    def exact_headers(r):
        return sorted(k for k,v in HEADERS.items() if r.headers.get(k)==v)
    values=canaries()
    with TemporaryDirectory(prefix="agentqa-security-lab-") as tmp:
        root=Path(tmp)
        try:
            archive=root/"approved.zip";shutil.copyfile(path,archive)
            v=verify_export(archive,candidate,approval,sha)
            check("approved_export",{"status":v["status"],"candidate_id":v["candidate"]["candidate_id"],"sha256":v["bundle_sha256"],"credential_scan":"PASS"})
            deps=environment_facts();check("direct_dependencies",sorted(deps["direct_dependencies"]))
            # Separate controller instance in-process; no requests to the live workspace.
            from ..dashboard.app import create_dashboard
            from ..release.inventory import ROOT
            with TestClient(create_dashboard(root/"controller",ROOT/"reports"),base_url="http://localhost") as c:
                h={"X-AgentQA-Local":"1"};body={"kind":"not-a-job"}
                r=c.get("/api/config");check("controller_config",r.status_code);check("controller_headers",exact_headers(r))
                r=c.get("/api/config",headers={"Host":"example.invalid"});check("nonlocal_host",r.status_code);check("denied_response_headers",exact_headers(r))
                check("missing_local_header",c.post("/api/jobs",json=body).status_code)
                check("foreign_origin",c.post("/api/jobs",json=body,headers={**h,"Origin":"http://example.invalid"}).status_code)
                check("cross_site_fetch",c.post("/api/jobs",json=body,headers={**h,"Sec-Fetch-Site":"cross-site"}).status_code)
                check("same_site_fetch",c.post("/api/jobs",json=body,headers={**h,"Sec-Fetch-Site":"same-site"}).status_code)
                check("non_json_write",c.post("/api/jobs",content="synthetic",headers={**h,"Content-Type":"text/plain"}).status_code)
                check("valid_origin_reaches_validation",c.post("/api/jobs",json=body,headers={**h,"Origin":"http://localhost","Sec-Fetch-Site":"same-origin"}).status_code)
                canary=values["api_key_canary"]
                r=c.post("/api/jobs",json={"kind":"invalid","extra":canary.decode()},headers=h)
                check("validation_input_not_echoed",r.status_code==422 and canary not in r.content and r.json()=={"detail":"Request schema validation failed"})
                check("unsupported_method",c.put("/api/jobs",json=body,headers=h).status_code)
                r=c.options("/api/jobs",headers={"Origin":"http://example.invalid","Access-Control-Request-Method":"POST"})
                check("cors_preflight",{"status":r.status_code,"allow_origin":"access-control-allow-origin" in r.headers})
                check("api_docs_disabled",c.get("/openapi.json").status_code)
                check("unknown_evidence",c.get("/api/reports/not-a-report").status_code)
                check("static_missing",c.get("/static/not-a-file").status_code)
                check("controller_no_jobs",c.get("/api/jobs").json())
            slot=Slot(tmp,"blue",archive,candidate,"DR-"+run_id[3:]);slot.start()
            check("staging_ready",slot.get("/health/ready")["code"])
            r=slot.get("/api/jobs","POST",{"X-AgentQA-Local":"1","Content-Type":"application/json"},'{"kind":"qa"}')
            check("staging_write_denied",{"status":r["code"],"detail":r["body"].get("detail")})
            check("staging_nonlocal_host",slot.get("/api/config",headers={"Host":"example.invalid"})["code"])
            for k,b in values.items():check(k,scan_bytes(b))
            check("split_canary",scan_bytes(b" "* (CHUNK-7)+values["api_key_canary"]))
            check("benign_control",scan_bytes(b"synthetic text and short placeholders"))
            check("sensitive_path_rejected",rejection(lambda:require_clean("fixture/.env")))
            for k,kind in (("unsafe_zip_rejected","unsafe"),("case_collision_zip_rejected","collision"),("linked_zip_rejected","linked")):
                check(k,archive_fixture(root/(kind+".zip"),kind))
            tampered=root/"tampered.zip";shutil.copyfile(archive,tampered)
            with tampered.open("ab") as f:f.write(b"synthetic alteration")
            check("tampered_approved_export_rejected",rejection(lambda:verify_export(tampered,candidate,approval,sha)))
            serialized=json.dumps(observations).encode()
            check("report_omits_canaries",all(b not in serialized for b in values.values()))
        except Exception as exc:
            # Do not persist exception strings, submitted values, local paths or traceback text.
            error=type(exc).__name__
        finally:
            try:
                if slot:slot.stop()
                observations.append({"id":"staging_cleanup","observed":slot is None or slot.stopped()})
            except Exception:
                observations.append({"id":"staging_cleanup","observed":False});error="CleanupError"
    result={"format":"agentqa-security-v1","run_id":run_id,"candidate_id":candidate["candidate_id"],"version":candidate["version"],
            "approved_zip_sha256":sha,"policy_hash":policy_hash(),"dependency_inventory":deps,"checks":observations,"error":error,
            "started_at":started,"finished_at":now(),"duration_seconds":round(time.monotonic()-tick,3)}
    result["result"]=score(result)
    return verify_record(result)

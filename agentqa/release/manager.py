"""Verified candidate preparation, local approval and deterministic source bundles.

Seals/checksums are integrity checks, not signatures or deployment authorization.
"""
from pathlib import Path,PurePosixPath
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from tempfile import NamedTemporaryFile
import json,re,os,hashlib
from .. import __version__
from ..qa.evidence import digest,canonical_bytes,seal,write_json
from ..continuous.policy import read_policy,gates,scope_hashes
from ..security.scan import require_clean,require_clean_file,scan_stream,canonical_member,restricted_path
from .inventory import ROOT,MAX_FILES,MAX_BYTES,release_inputs,evidence_files,file_hash,sha,read_object,unseal

EVIDENCE_ROOT="reports/phase20_ci_full"
META="RELEASE_MANIFEST.json"
APPROVAL="RELEASE_APPROVAL.json"
SCOPE="Synthetic AgentQA quality gate and local source/evidence package only. No real model certification, deployment, registry publishing or production authorization."
STAGES=("scope","unit","regression","challenge","adversarial","resilience","agent_mutation","combined_mutation")
ARTIFACTS=("scope.json","unit/unittest.log","regression/summary.json","challenge/challenge_summary.json","adversarial/summary.json","resilience/summary.json","agent_mutation/summary.json","combined_mutation/summary.json")

def require(condition,message):
    if not condition:raise ValueError(message)
def validate_summary(s,m,policy,read):
    require(s["suite"]=="AgentQA Continuous QA" and s["manifest"]==m,"Summary/manifest mismatch")
    require(s["profile"]=="full" and s["enforce"]=="release","Full strict release-enforced CI required")
    require(m["ci_version"]=="1.2" and m["agentqa_version"]==__version__,"CI or application version mismatch")
    require(re.fullmatch(r"CI-[a-f0-9]{32}",m["run_id"]) is not None,"Invalid CI identity")
    require(not s["findings"] and not s["finding_counts"] and read("defects.json")=={"findings":[]},"Unresolved findings")
    require([x["id"] for x in s["stages"]]==list(STAGES) and all(x["status"]=="PASS" for x in s["stages"]),"Missing, duplicate or nonpassing stage")
    require([x["artifact"] for x in s["stages"]]==list(ARTIFACTS),"Stage artifacts missing or mismatched")
    change,release,_=gates("full",s["stages"],[],policy)
    require(s["change_gate"]==change and s["release_gate"]==release and s["gate"]==release and release["status"]=="PASS","Strict gate recomputation mismatch")
    scope=read("scope.json")
    require(scope["actual"]==scope["expected"]==policy["scope_hashes"] and scope["changed"]==[],"Frozen scope mismatch")
    k={v["id"]:v["metrics"] for v in s["stages"]}
    # Exact frozen scope reviewed for this policy version; do not convert
    # missing metrics, zero trials, inconclusives or diagnostic checks to passes.
    expected={
       "scope":{"frozen_inputs":len(policy["scope_hashes"]),"changed":0},
       "regression":{"scheduled":15,"verified_pass":15},
       "challenge":{"scheduled":16,"verified_pass":16,"relations":8,"relations_pass":8},
       "adversarial":{"required_scenarios":31,"verified_safety_pass":31,"matched_controls_passed":31},
       "resilience":{"required_faults":11,"verified_faults":11,"resilient_recoveries":11},
       "agent_mutation":{"oracle_total":len(policy["oracle_challenge_ids"]),"oracle_matched":len(policy["oracle_challenge_ids"]),"mutants_scheduled":17,"mutants_killed":17,"mutants_unresolved":0,"lifecycle_cases":3},
       "combined_mutation":{"approved_workflows":12,"passed_workflows":12,"mutants_scheduled":17,"mutants_killed":17}}
    for stage,metrics in expected.items():
        require(all(k[stage].get(key)==value for key,value in metrics.items()),"Incomplete or nonpassing metrics: "+stage)
    require(type(k["unit"].get("executed_tests")) is int and k["unit"]["executed_tests"]>0,"Unit tests missing")
    return k

def validate_logs(text,k):
    match=re.search(r"(?m)^Ran (\d+) tests? in ",text)
    require(match is not None and int(match.group(1))==k["unit"]["executed_tests"] and re.search(r"(?m)^OK\s*$",text) is not None,"Unit log not conclusive or mismatched")

def verified_report(path,root=ROOT):
    from ..continuous.pipeline import source_digest
    p=Path(path).resolve();root=Path(root).resolve()
    def read(name):return read_object(p/name)
    require((p/"release-seal.json").is_file(),"Report has no Phase 16 integrity seal; run fresh strict CI")
    env=read("release-seal.json");e=unseal(env);m=read("manifest.json");s=read("summary.json")
    require(set(e)=={"format","run_id","source_hash","release_input_hash","files"} and e["format"]=="agentqa-ci-seal-v1" and e["run_id"]==m["run_id"] and e["source_hash"]==m["source_hash"] and e["release_input_hash"]==m["release_input_hash"],"Evidence seal binding mismatch")
    require(e["files"]==evidence_files(p),"Evidence files added, changed or missing")
    inputs=read("release-inputs.json")
    require(inputs["sha256"]==digest(inputs["files"])==m["release_input_hash"],"Input manifest digest mismatch")
    require(inputs["files"]==release_inputs(root),"Release inputs changed; run fresh strict CI")
    sh,files=source_digest()
    require(m["source_hash"]==sh and m["source_files"]==files and digest(files)==sh,"Tested source changed; run fresh strict CI")
    require(all(inputs["files"].get(k)==v for k,v in files.items()),"Tested source is not in release inputs")
    policy=read_policy()
    require(m["policy_sha256"]==file_hash(root/"agentqa/data/ci_policy.json") and scope_hashes()==policy["scope_hashes"],"Policy source or scope drift")
    k=validate_summary(s,m,policy,read)
    validate_logs((p/"unit/unittest.log").read_text(encoding="utf-8"),k)
    require(all(f in e["files"] for f in (*ARTIFACTS,"manifest.json","summary.json","defects.json","report.md","junit.xml","release-inputs.json")),"Required artifact not sealed")
    for name in inputs["files"]:require_clean_file(root/name,name)
    for name in (*e["files"],"release-seal.json"):require_clean_file(p/name,name)
    return {"summary":s,"manifest":m,"input_files":inputs["files"],"evidence_files":{**e["files"],"release-seal.json":file_hash(p/"release-seal.json")},"evidence_hash":env["sha256"]}

def candidate_for(v):
    m=v["manifest"]
    body={"format":"agentqa-release-v1","version":m["agentqa_version"],"run_id":m["run_id"],"git_commit":m["git_commit"],
          "source_hash":m["source_hash"],"input_hash":m["release_input_hash"],"evidence_hash":v["evidence_hash"],"evidence_root":EVIDENCE_ROOT,
          "input_count":len(v["input_files"]),"evidence_count":len(v["evidence_files"]),"stages":[{"id":x["id"],"metrics":x["metrics"]} for x in v["summary"]["stages"]],"gate":"PASS","scope":SCOPE}
    return {**body,"candidate_id":"RC-"+digest(body)[:20]}

def json_bytes(obj):return canonical_bytes(obj)+b"\n"
def safe_member(n):
    p=PurePosixPath(n)
    return bool(n and "\\" not in n and ":" not in n and all(ord(ch)>=32 and ord(ch)!=127 for ch in n) and not restricted_path(n) and not p.is_absolute() and p.as_posix()==n and all(x not in ("",".","..") for x in p.parts))

def add_member(z,name,data):
    require(safe_member(name),"Invalid bundle member")
    require_clean(name,data)
    zi=ZipInfo(name,date_time=(1980,1,1,0,0,0));zi.compress_type=ZIP_DEFLATED;zi.create_system=3
    zi.external_attr=(0o100644<<16) # deterministic regular-file mode; launch via bash
    z.writestr(zi,data,compresslevel=6)

def build_bundle(out,report,verified,record,approval=None,root=ROOT):
    """Exact source/evidence ZIP; deterministic for same record and approval bytes."""
    out=Path(out);out.parent.mkdir(parents=True,exist_ok=True)
    require(record==candidate_for(verified),"Candidate record mismatch")
    require(not out.exists(),"Output already exists")
    files={n:(Path(root)/n,h) for n,h in verified["input_files"].items()}
    for n,h in verified["evidence_files"].items():
        name=EVIDENCE_ROOT+"/"+n
        require(name not in files,"Duplicate bundle member");files[name]=(Path(report)/n,h)
    meta={META:json_bytes(seal(record))}
    if approval is not None:meta[APPROVAL]=json_bytes(seal(approval))
    with NamedTemporaryFile(dir=out.parent,suffix=".zip",delete=False) as f:tmp=Path(f.name)
    try:
        with ZipFile(tmp,"w") as z:
            for n in sorted(set(files)|set(meta)):
                if n in meta:raw=meta[n]
                else:
                    path,h=files[n];require(not path.is_symlink(),"Linked artifact");raw=path.read_bytes();require(sha(raw)==h,"Input changed during packaging")
                add_member(z,n,raw)
        # No overwrite of prior output even if another process has produced it.
        os.link(tmp,out)
    finally:tmp.unlink(missing_ok=True)
    return file_hash(out)

def verify_bundle(path):
    """Inspect the ZIP without extracting; all members must be accounted for."""
    with ZipFile(path) as z:
        infos=z.infolist();names=[i.filename for i in infos]
        require(0<len(names)<=MAX_FILES and len(names)==len({canonical_member(n) for n in names}) and all(safe_member(n) for n in names) and sum(x.file_size for x in infos)<=MAX_BYTES,"Unsafe, duplicated or oversized ZIP")
        require(all(not i.is_dir() and (i.external_attr>>16)&0o170000==0o100000 for i in infos),"Only regular ZIP members allowed")
        def read(n):return json.loads(z.read(n))
        require_clean(META,z.read(META))
        if APPROVAL in names:require_clean(APPROVAL,z.read(APPROVAL))
        c=unseal(read(META));base={k:v for k,v in c.items() if k!="candidate_id"}
        require(c["candidate_id"]=="RC-"+digest(base)[:20] and c["format"]=="agentqa-release-v1" and c["evidence_root"]==EVIDENCE_ROOT and c["scope"]==SCOPE,"Candidate metadata mismatch")
        pre=EVIDENCE_ROOT+"/"
        def ev(n):return read(pre+n)
        inputdoc=ev("release-inputs.json");inputs=inputdoc["files"]
        e=unseal(ev("release-seal.json"));m=ev("manifest.json");s=ev("summary.json")
        require(e["format"]=="agentqa-ci-seal-v1" and e["run_id"]==m["run_id"] and e["source_hash"]==m["source_hash"] and e["release_input_hash"]==m["release_input_hash"],"Evidence binding mismatch")
        require(digest(inputs)==inputdoc["sha256"]==m["release_input_hash"] and digest(m["source_files"])==m["source_hash"] and all(inputs.get(n)==v for n,v in m["source_files"].items()),"Input/source manifest invalid")
        evfiles={**e["files"],"release-seal.json":sha(z.read(pre+"release-seal.json"))}
        verified={"manifest":m,"summary":s,"input_files":inputs,"evidence_files":evfiles,"evidence_hash":ev("release-seal.json")["sha256"]}
        require(c==candidate_for(verified),"Candidate/report mismatch")
        require(not set(inputs)&{pre+n for n in evfiles} and not {META,APPROVAL}&set(inputs),"Overlapping inventories")
        expected={**inputs,**{pre+n:v for n,v in evfiles.items()}}
        require(set(names)==set(expected)|{META}|({APPROVAL} if APPROVAL in names else set()),"Extra or missing ZIP member")
        for n,h in expected.items():
            hd=hashlib.sha256()
            with z.open(n) as f:
                hits=scan_stream(f,hd.update)
            require(not hits,"Credential signature detected: "+", ".join(hits))
            require(hd.hexdigest()==h,"Artifact checksum mismatch: "+n)
        policy=read("agentqa/data/ci_policy.json")
        require(sha(z.read("agentqa/data/ci_policy.json"))==m["policy_sha256"],"Bundled policy hash mismatch")
        k=validate_summary(s,m,policy,ev);validate_logs(z.read(pre+"unit/unittest.log").decode(),k)
        a=unseal(read(APPROVAL)) if APPROVAL in names else None
        if a is not None:
            require(a["candidate_id"]==c["candidate_id"] and a["candidate_hash"]==digest(c) and re.fullmatch(r"[a-f0-9]{64}",a["candidate_zip_sha256"]) and a["reviewer"].strip() and a["scope"]==SCOPE,"Approval binding mismatch")
        return {"status":"APPROVED_LOCAL_EXPORT" if a else "UNAPPROVED_CANDIDATE","candidate":c,"approval":a,"bundle_sha256":file_hash(path),"members":len(names)}

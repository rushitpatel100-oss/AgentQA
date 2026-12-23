"""Bounded deterministic artifact manifests; no signed authenticity claim."""
from pathlib import Path
import hashlib,json
from ..qa.evidence import digest,seal,write_json
from ..security.scan import require_clean,canonical_member

ROOT=Path(__file__).resolve().parents[2]
# Explicit historical fixtures used by tests/dashboard. Never include a fresh CI
# output, local workspace, credentials, caches or generated release output.
HISTORICAL=(
 "phase3_development","phase4_chaos","phase5_mutation","phase6_regression","phase6_chaos","phase6_planner",
 "phase8_ci_full","phase9_adversarial","phase9_adversarial_before","phase9_ci_full",
 "phase10_modelbench_mock","phase10_modelbench_full_mock","phase10_ci_full","phase11_ci_full",
 "phase12_ci_full","phase12_modelbench_mock","phase13_ci_full","phase14_ci_full","phase15_ci_full","phase15_learning_demo","phase16_ci_full","phase16_release_demo","phase17_ci_full","phase17_deployment_demo","phase18_ci_full","phase18_performance_demo","phase19_ci_full","phase19_security_demo",
)
SOURCE_DIRS=("agentqa","tests",".github","scripts","spec","docs","contracts")
ROOT_FILES=("README.md","pyproject.toml","requirements.txt","requirements-test.txt",".gitignore")
MAX_FILES=20000
MAX_BYTES=512*1024*1024

def sha(data):return hashlib.sha256(data).hexdigest()
def file_hash(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()

def paths(root,base,*,exclude_cache):
    p=root/base
    if p.is_symlink() or not p.is_dir():raise ValueError("Missing or linked inventory directory: "+base)
    for child in sorted(p.rglob("*")):
        rel=child.relative_to(root)
        if exclude_cache and (any(x in ("__pycache__",".pytest_cache",".DS_Store",".venv") for x in rel.parts) or child.suffix==".pyc"):continue
        if child.is_symlink():raise ValueError("Linked artifact not allowed")
        if child.is_file():yield rel.as_posix()
        elif not child.is_dir():raise ValueError("Nonregular artifact")

def inventory(root,names):
    root=Path(root).resolve();files={};size=0;canonical=set()
    for name in sorted(set(names)):
        require_clean(name)
        key=canonical_member(name)
        if key in canonical:raise ValueError("Case or normalization collision in inventory")
        canonical.add(key)
        p=root/name
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):raise ValueError("Missing, linked or unsafe artifact")
        size+=p.stat().st_size
        if len(files)>=MAX_FILES or size>MAX_BYTES:raise ValueError("Inventory exceeds bounds")
        files[name]=file_hash(p)
    if not files:raise ValueError("Empty inventory")
    return files

def release_inputs(root=ROOT):
    root=Path(root).resolve()
    names=list(ROOT_FILES)+[p.name for p in root.glob("*.py")]+[p.name for p in root.glob("*.sh")]
    for base in SOURCE_DIRS:names+=list(paths(root,base,exclude_cache=True))
    for base in HISTORICAL:names+=list(paths(root,"reports/"+base,exclude_cache=True))
    return inventory(root,names)

def evidence_files(out):
    out=Path(out).resolve()
    return inventory(out,(n for n in paths(out,".",exclude_cache=False) if n!="release-seal.json"))

def read_object(path):
    p=Path(path)
    if p.stat().st_size>32*1024*1024:raise ValueError("JSON artifact exceeds bound")
    obj=json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(obj,dict):raise ValueError("Expected object")
    return obj

def unseal(obj):
    if set(obj)!={"payload","sha256"} or not isinstance(obj["payload"],dict) or digest(obj["payload"])!=obj["sha256"]:raise ValueError("Seal invalid")
    return obj["payload"]

def seal_report(out,manifest):
    out=Path(out)
    if (out/"release-seal.json").exists():raise ValueError("Evidence already sealed")
    files=evidence_files(out)
    payload={"format":"agentqa-ci-seal-v1","run_id":manifest["run_id"],"source_hash":manifest["source_hash"],
             "release_input_hash":manifest["release_input_hash"],"files":files}
    write_json(out/"release-seal.json",seal(payload))
    return payload

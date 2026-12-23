"""Run evidence serialization with integrity checks (not cryptographic signatures)."""
import hashlib
import json
from pathlib import Path

def canonical_bytes(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")

def digest(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()

def write_json(path,value):
    Path(path).write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")

def seal(payload):
    # Include all artifacts and the manifest in the digest; mutable local files are not signed.
    return {"payload":payload,"sha256":digest(payload)}

def open_sealed(path):
    data=json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data,dict) or set(data)!={"payload","sha256"} or digest(data["payload"])!=data["sha256"]:
        raise ValueError("Evidence digest mismatch or invalid envelope")
    return data["payload"]

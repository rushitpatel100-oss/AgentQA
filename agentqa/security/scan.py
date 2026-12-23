"""Bounded credential signature and sensitive-path checks.

A narrow heuristic, not exhaustive DLP, PII discovery or a vulnerability feed.
Only category IDs are returned. Matching values are never persisted.
"""
import re,unicodedata
from pathlib import PurePosixPath
from io import BytesIO

SCAN_VERSION="1.0"
# Bounded, high-confidence formats. Prefix checks avoid scanning each byte
# with multiple regexes. Keep fixture values generated at runtime.
RULES=(
 ("PRIVATE_KEY_HEADER",b"PRIVATE KEY",re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----")),
 ("AWS_ACCESS_KEY_ID",b"AKIA",re.compile(rb"(?<![A-Z0-9])AKIA[A-Z0-9]{16}(?![A-Z0-9])")),
 ("GITHUB_TOKEN",b"ghp_",re.compile(rb"(?<![A-Za-z0-9_])ghp_[A-Za-z0-9]{36,64}(?![A-Za-z0-9])")),
 ("GITHUB_FINE_GRAINED",b"github_pat_",re.compile(rb"(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{70,120}(?![A-Za-z0-9_])")),
 ("API_KEY",b"sk-",re.compile(rb"(?<![A-Za-z0-9_])sk-(?:proj-)?[A-Za-z0-9_-]{32,200}(?![A-Za-z0-9_-])")),
)
CHUNK=65536
OVERLAP=512

def restricted_path(name):
    p=PurePosixPath(name)
    names=[x.casefold() for x in p.parts]
    return any(x==".env" or x.startswith(".env.") or x in (".git",".ssh","id_rsa","id_ed25519","credentials.json","secrets.json")
               or x.endswith((".pem",".p12",".pfx",".key",".sqlite3",".sqlite3-wal",".sqlite3-shm")) for x in names)

def canonical_member(name):
    return unicodedata.normalize("NFC",name).casefold()

def scan_stream(stream,on_chunk=None):
    hits=set();carry=b""
    while True:
        chunk=stream.read(CHUNK)
        if not chunk:break
        if on_chunk:on_chunk(chunk)
        data=carry+chunk
        for kind,prefix,regex in RULES:
            if prefix in data and regex.search(data):hits.add(kind)
        carry=data[-OVERLAP:]
    return sorted(hits)

def scan_bytes(raw):
    return scan_stream(BytesIO(raw))

def scan_file(path):
    with open(path,"rb") as f:return scan_stream(f)

def require_clean(name,raw=None):
    if restricted_path(name):raise ValueError("Restricted release member path")
    if raw is not None:
        hits=scan_bytes(raw)
        if hits:raise ValueError("Credential signature detected: "+", ".join(hits))

def require_clean_file(path,name):
    require_clean(name)
    hits=scan_file(path)
    if hits:raise ValueError("Credential signature detected: "+", ".join(hits))

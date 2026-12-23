"""Reviewed defensive check roster; expected observations are independently derived."""
from .scan import SCAN_VERSION
from .boundary import HEADERS
from ..qa.evidence import digest

SCOPE="Local defensive HTTP boundaries, reviewed credential signatures, archive structure and pinned direct-dependency inventory only. No external target, exhaustive PII discovery, live CVE feed, penetration-test certification or authenticated production deployment."
DEPENDENCIES=["fastapi","httpx","jsonschema","pydantic","uvicorn"]
def expected_checks(candidate_id,zip_sha):
    return {
      "approved_export":{"status":"APPROVED_LOCAL_EXPORT","candidate_id":candidate_id,"sha256":zip_sha,"credential_scan":"PASS"},
      "direct_dependencies":DEPENDENCIES,
      "controller_config":200,"controller_headers":sorted(HEADERS),
      "nonlocal_host":403,"denied_response_headers":sorted(HEADERS),
      "missing_local_header":403,"foreign_origin":403,"cross_site_fetch":403,"same_site_fetch":403,
      "non_json_write":415,"valid_origin_reaches_validation":422,"validation_input_not_echoed":True,"unsupported_method":405,
      "cors_preflight":{"status":405,"allow_origin":False},"api_docs_disabled":404,
      "unknown_evidence":404,"static_missing":404,"controller_no_jobs":[],
      "staging_ready":200,"staging_write_denied":{"status":403,"detail":"Staging read-only"},
      "staging_nonlocal_host":403,
      "private_key_canary":["PRIVATE_KEY_HEADER"],"aws_canary":["AWS_ACCESS_KEY_ID"],
      "github_canary":["GITHUB_TOKEN"],"github_fine_grained_canary":["GITHUB_FINE_GRAINED"],"api_key_canary":["API_KEY"],
      "split_canary":["API_KEY"],"benign_control":[],"sensitive_path_rejected":True,
      "unsafe_zip_rejected":True,"case_collision_zip_rejected":True,"linked_zip_rejected":True,
      "tampered_approved_export_rejected":True,"report_omits_canaries":True,"staging_cleanup":True
    }

def score(d):
    expected=expected_checks(d["candidate_id"],d["approved_zip_sha256"])
    rows=d["checks"];seen=[r["id"] for r in rows]
    if len(set(seen))!=len(seen) or not set(seen)<=set(expected):raise ValueError("Unknown or duplicate security checks")
    results=[{"id":r["id"],"observed":r["observed"],"expected":expected[r["id"]],
              "status":"PASS" if r["observed"]==expected[r["id"]] else "FAIL"} for r in rows]
    blockers=[r["id"] for r in results if r["status"]!="PASS"]
    blockers.extend(x for x in expected if x not in seen)
    if d["error"] is not None:blockers.append("INFRASTRUCTURE_ERROR")
    return {"status":"BLOCKED" if blockers else "PASS","blockers":blockers,"checks":results,
            "passed_checks":sum(r["status"]=="PASS" for r in results),"scheduled_checks":len(expected),"scope":SCOPE}

def policy_hash():
    return digest({"scan_version":SCAN_VERSION,"check_roster":list(expected_checks("id","sha").keys()),"headers":HEADERS,"dependencies":DEPENDENCIES})

def verify_record(d):
    if d["format"]!="agentqa-security-v1" or d["policy_hash"]!=policy_hash() or d["result"]!=score(d):
        raise ValueError("Security record or replay mismatch")
    return d

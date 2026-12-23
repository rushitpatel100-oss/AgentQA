"""Local release candidate creation and offline ZIP verification."""
import argparse,json
from zipfile import BadZipFile
from pathlib import Path
from .manager import verified_report,candidate_for,build_bundle,verify_bundle
from ..qa.evidence import write_json,digest

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    for name in ("check","candidate"):
        c=sub.add_parser(name);c.add_argument("--report",type=Path,required=True)
        if name=="candidate":c.add_argument("--output-dir",type=Path,required=True)
    v=sub.add_parser("verify");v.add_argument("--bundle",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.cmd=="verify":result=verify_bundle(a.bundle)
        else:
            evidence=verified_report(a.report);record=candidate_for(evidence)
            result={"status":"ELIGIBLE","candidate":record,"candidate_hash":digest(record)}
            if a.cmd=="candidate":
                a.output_dir.mkdir(parents=True,exist_ok=False)
                out=a.output_dir/(record["candidate_id"]+"-candidate.zip")
                h=build_bundle(out,a.report,evidence,record)
                verification=verify_bundle(out)
                if verification["bundle_sha256"]!=h:raise ValueError("Bundle verification mismatch")
                result.update(status="UNAPPROVED_CANDIDATE",zip_sha256=h,filename=out.name)
                write_json(a.output_dir/"candidate.json",result)
                (a.output_dir/"SHA256SUMS.txt").write_text(h+"  "+out.name+"\n")
        print(json.dumps(result,indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError,AttributeError,BadZipFile) as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e)},indent=2));return 2

if __name__=="__main__":raise SystemExit(main())

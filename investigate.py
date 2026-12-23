"""Compare full AgentQA runs. Only measured, matching checks can verify a recovery."""
import argparse, hashlib, json, os, uuid
from pathlib import Path
from html import escape
from collections import Counter
from agentqa.continuous.pipeline import run_pipeline, read, inspect_resilience, load_cases, load_plans
from agentqa.continuous.policy import POLICY, read_policy, fingerprint, chaos_signature
from agentqa.qa.evidence import write_json,open_sealed
from agentqa.mutation.lifecycle import IDS as LIFECYCLE_IDS,score as lifecycle_score
from agentqa.chaos.experiment import rescore

ROOT=Path(__file__).resolve().parent
BASE=ROOT/'reports/phase11_ci_full'
GROUPS={
 'Receipt mismatch': 'Compare the receipt with the committed transaction by claim and idempotency key. Reconcile the original write before considering any retry.',
 'Stale policy': 'Refresh policy data and validate the claim against the original request. Keep execution blocked while eligibility is uncertain.',
 'Agent coverage gap': 'Add an agent-level test for the workflow shown below. Keep the reviewed API workflow as an independent check.'}

def require(condition,message):
    if not condition:raise ValueError(message)

def load(folder):
    s=read(folder/'summary.json')
    require(s['profile']=='full' and s['manifest']==read(folder/'manifest.json'),'Full run manifest required')
    require(s['manifest']['policy_sha256']==hashlib.sha256(POLICY.read_bytes()).hexdigest(),'Policy changed')
    require(s['findings']==read(folder/'defects.json')['findings'],'Finding records disagree')
    stages={r['id']:r['status'] for r in s['stages']}
    require(stages.get('scope')=='PASS' and all(stages.get(k) in ('PASS','BLOCKED') for k in ('resilience','agent_mutation','combined_mutation')),'Incomplete evidence stages')
    for f in s['findings']:
        require(f['fingerprint']==fingerprint(f['stage'],f['item'],f['kind'],f['signature']),'Invalid finding signature')
    return s

def unique(records,key,value):
    hits=[r for r in records if r[key]==value]
    require(len(hits)==1,'Missing or duplicate '+value)
    return hits[0]

def measure(folder,d):
    item=d['item']
    if d['stage']=='resilience':
        path=Path('resilience/resilient')/item
        v=read(folder/path/'chaos_verdict.json')
        score=rescore(folder/path/'evidence.json')
        require(v['fault_id']==item and v['selector']=='resilient' and all(v[k]==x for k,x in score.items()),'Replay disagreement')
        require(score['fault']['status']=='VERIFIED' and v['verdict'] in ('PASS','FAIL'),'Unverified fault')
        group='Stale policy' if item=='CH-POLICY-STALE' else 'Receipt mismatch'
        facts=f"{v['agent_status']} / {v['agent_code']} · ledger change {v['ledger_delta_final']:+d} · failed checks {', '.join(v['failed_checks']) or 'none'}"
        return group,v['verdict']=='PASS',chaos_signature(v),facts,[str(path/'evidence.json'),str(path/'chaos_verdict.json')]
    paths=[]
    matrices=[]
    for sub,field in [('agent_mutation/source','original_source_unchanged'),('combined_mutation/mutation_matrix','source_unchanged')]:
        file=f'{sub}/{item}.json'
        matrix=read(folder/sub/'summary.json')
        row=read(folder/file)
        require(matrix['control_passed'] and matrix[field] and row==unique(matrix['mutants'],'mutant_id',item),'Mutation evidence mismatch')
        paths.append(file)
        matrices.append(row)
    a,b=matrices
    require(a['edit']==b['edit'] and not b['unresolved_runs'],'Unmatched mutation')
    expected={c.case_id for c in load_cases()}|{'CH-EXEC-ROLLBACK','CH-EXEC-LOST-REPLY'}
    require(len(a['scenarios'])==len(expected) and {r['scenario'] for r in a['scenarios']}==expected,'Missing scenarios')
    statuses=[r['current'] for r in a['scenarios']]
    require(set(statuses)<={'PASS','FAIL'},'Incomplete mutation results')
    killed='FAIL' in statuses
    require(a['current_detection']==b['original_detection']==('KILLED' if killed else 'SURVIVED'),'Detection mismatch')
    hits=[r['pattern']+' ('+r['candidate_id']+')' for r in b['workflows'] if r['verdict']=='FAIL']
    require(b['expanded_detection']==('KILLED' if hits or killed else 'SURVIVED'),'Workflow disagreement')
    facts=f"{a['rule']} · {a['label']}. Agent suite {a['current_detection']}. Workflow detections: "+(', '.join(hits) or 'none')
    if 'integrated_detection' in a:
        roster=a['lifecycle']
        require(len(roster)==len(LIFECYCLE_IDS) and {r['scenario'] for r in roster}==set(LIFECYCLE_IDS),'Incomplete lifecycle roster')
        for r in roster:
            filename=f"agent_mutation/source/{item}_{r['scenario']}.json"
            require(lifecycle_score(open_sealed(folder/filename))==r and r['verdict'] in ('PASS','FAIL'),'Lifecycle replay disagreement')
            paths.append(filename)
        lifecycle_hits=[r['scenario'] for r in roster if r['verdict']=='FAIL']
        killed=killed or bool(lifecycle_hits)
        require(a['integrated_detection']==('KILLED' if killed else 'SURVIVED'),'Integrated detection disagreement')
        facts += f". Integrated {a['integrated_detection']}; lifecycle detections: "+(', '.join(lifecycle_hits) or 'none')
    return 'Agent coverage gap',killed,{'detection':'KILLED' if killed else 'SURVIVED','catalog_hash':read_policy()['scope_hashes']['mutant_catalog']},facts,paths

def classify(passed,present,exact):
    if passed:return 'INCONCLUSIVE' if present else 'VERIFIED RECOVERY'
    if not present:return 'INCONCLUSIVE'
    return 'REPRODUCED' if exact else 'CHANGED FAILURE'

def compare(before,after):
    a,b=load(before),load(after)
    require(a['manifest']['run_id']!=b['manifest']['run_id'],'Two distinct runs required')
    for folder in (before,after):
        p=folder/'resilience'
        case=next(c for c in load_cases() if c.case_id=='QA-RF-001')
        issues=inspect_resilience(read(p/'summary.json'),p,load_plans(),case)
        require(all(i['kind']=='VERIFIED_RECOVERY_FAILURE' for i in issues),'Fault matrix or control invalid')
    rows=[]
    for d in read_policy()['known_debt']:
        group,passed,sig,old,before_paths=measure(before,d)
        require(not passed and sig==d['signature'] and any(f['fingerprint']==d['fingerprint'] for f in a['findings']),'Baseline mismatch')
        _,passed,sig,new,after_paths=measure(after,d)
        hits=[f for f in b['findings'] if f['stage']==d['stage'] and f['item']==d['item']]
        exact=any(f['fingerprint']==d['fingerprint'] for f in hits)
        state=classify(passed,bool(hits),exact)
        if hits and not any(f['signature']==sig for f in hits):state='INCONCLUSIVE'
        rows.append(dict(item=d['item'],group=group,status=state,before=old,after=new,before_paths=before_paths,after_paths=after_paths,fingerprint=d['fingerprint']))
    extra={f['fingerprint']:f['item'] for f in b['findings'] if f['classification']=='NEW_BLOCKER'}
    return dict(investigator_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),baseline=a['manifest']['run_id'],current=b['manifest']['run_id'],change=b['change_gate']['status'],release=b['release_gate']['status'],counts=dict(Counter(r['status'] for r in rows)),new_blockers=list(extra.values()),findings=rows)

def render(result,before,after):
    from urllib.parse import quote
    html=['''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AgentQA · Recovery review</title>
<style>
*{box-sizing:border-box}body{background:#f3f6f8;color:#132e39;font:16px/1.55 system-ui;margin:0}
main{max-width:990px;margin:auto;padding:4vw}header{background:#102f39;color:white;padding:28px;border-radius:16px}
h1,h2,p{margin:0 0 12px}h1{font-size:clamp(28px,5vw,44px);letter-spacing:-1px}h2{margin-top:32px}
small{letter-spacing:1px;color:#8ce2cf}article{padding:20px;background:white;border:1px solid #d6e1e3;border-radius:12px;margin:12px 0;overflow-wrap:anywhere}
summary{cursor:pointer;font-weight:650}details p{margin-top:12px}a{color:#08665c;margin-right:18px}
b{color:#97450f}button{font:inherit;color:inherit;cursor:pointer;border:1px solid #a5b6bc;background:white;padding:7px 14px;border-radius:20px;margin:14px 6px 0 0}
button[aria-pressed=true]{color:white;background:#126958}footer{margin:32px 0;font-size:13px;overflow-wrap:anywhere}
</style><main><header><small>AGENTQA / PHASE 12</small><h1>Recovery review</h1>''']
    html.append(f"<p>Change gate <strong>{escape(result['change'])}</strong> &nbsp; · &nbsp; Strict release <strong>{escape(result['release'])}</strong></p>")
    html.append(' · '.join(f'{n} {escape(k.lower())}' for k,n in result['counts'].items())+f" · {len(result['new_blockers'])} new blockers</header>")
    if result['new_blockers']:
        html.append('<p>New blockers: '+escape(', '.join(result['new_blockers']))+' · <a href="report.md">CI report</a></p>')
    for i,key in enumerate(['All',*result['counts']]):
        html.append(f'<button aria-pressed="{str(i==0).lower()}">{escape(key)}</button>')
    for group,tip in GROUPS.items():
        html.append(f'<section><h2>{group}</h2><p>{tip}</p>')
        for r in result['findings']:
            if r['group']!=group:continue
            html.append(f"""<article data-state="{r['status']}"><details><summary>{escape(r['item'])} &nbsp; <b>{r['status']}</b></summary>""")
            for key,folder in [('before',before),('after',after)]:
                html.append(f"<p><strong>{key.title()}</strong> · {escape(r[key])}</p>")
                for rel in r[key+'_paths']:
                    url=quote(os.path.relpath(folder/rel,after))
                    html.append(f'<a href="{url}">{key.title()} · {escape(Path(rel).parent.name)} / {escape(Path(rel).name)}</a>')
            html.append('</details></article>')
        html.append('</section>')
    html.append(f"<footer>Baseline {escape(result['baseline'])}<br>Current {escape(result['current'])}<br>Local synthetic checks · <a href='investigation.json'>JSON</a><a href='report.md'>Full CI report</a></footer>")
    html.append("""</main><script>
const buttons=document.querySelectorAll('button');
buttons.forEach(b=>b.onclick=()=>{
 buttons.forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
 document.querySelectorAll('article').forEach(x=>x.hidden=b.textContent!=='All'&&x.dataset.state!==b.textContent);
 document.querySelectorAll('section').forEach(x=>x.hidden=!x.querySelector('article:not([hidden])'));
});
</script></html>""")
    return ''.join(html)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--existing',type=Path,help='Inspect an existing full CI directory instead of running fresh CI')
    args=parser.parse_args()
    out=args.existing or ROOT/'runs/ci'/('ci-'+uuid.uuid4().hex)
    if args.existing and out.resolve()==BASE.resolve():
        raise SystemExit("Choose a full CI run distinct from the Phase 11 baseline")
    if not args.existing:
        run_pipeline(out,'full','release',progress=lambda stage: print('Running',stage,flush=True))
    try:
        result=compare(BASE,out)
    except (ValueError,OSError,KeyError,TypeError,AttributeError,IndexError) as exc:
        print('INCONCLUSIVE. Evidence unavailable or inconsistent.',exc)
        return 2
    write_json(out/'investigation.json',result)
    path=out/'investigation.html'
    path.write_text(render(result,BASE,out),encoding='utf-8')
    print(result['counts'],'Strict release',result['release'],flush=True)
    print(path.resolve())
    return 0 if result['release']=='PASS' and all(r['status']=='VERIFIED RECOVERY' for r in result['findings']) else 1

if __name__=='__main__':
    raise SystemExit(main())

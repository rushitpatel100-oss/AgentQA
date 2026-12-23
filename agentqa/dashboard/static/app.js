"use strict";
const $=id=>document.getElementById(id);
const state={view:"overview",config:null,reports:[],jobs:[],selected:{},plan:null,planIds:new Set(),renderId:0,detailId:0};
const labels={portfolio:"Portfolio Release",overview:"Overview",qa:"Agent QA",chaos:"Chaos Lab",mutation:"Mutation Lab",planner:"QA Planner",workflows:"Workflows",adversarial:"Adversarial Lab",modelbench:"Model Benchmark",ci:"Continuous QA",monitoring:"Monitoring",triage:"Defect Triage",learning:"Regression Learning",release:"Release Management",deployment:"Deployment Readiness",performance:"Performance Lab",security:"Security Lab",runs:"Run history"};
function el(tag,attr={},...children){
  const n=document.createElement(tag);
  for(const [k,v] of Object.entries(attr)){if(v===null||v===undefined||v===false)continue;if(k==="class")n.className=v;else if(k==="text")n.textContent=v;else if(k.startsWith("on"))n.addEventListener(k.slice(2),v);else if(k==="checked"||k==="disabled"||k==="selected")n[k]=!!v;else if(k==="value")n.value=v;else n.setAttribute(k,String(v));}
  function add(v){if(Array.isArray(v))v.forEach(add);else if(v instanceof Node)n.append(v);else if(v!==null&&v!==undefined)n.append(document.createTextNode(String(v)));}
  children.forEach(add);return n;
}
const div=(cls,...ch)=>el("div",{class:cls},...ch);
const text=(tag,value,cls)=>el(tag,{class:cls},value);
const btn=(label,action,cls="secondary")=>el("button",{class:"btn "+cls,type:"button",onclick:action},label);
function badge(v){const k=String(v??"UNAVAILABLE").toLowerCase();return el("span",{class:"badge "+(/^[a-z_]+$/.test(k)?k:"default")},String(v??"UNAVAILABLE"));}
function pct(a,b){return b?Math.round(a/b*1000)/10:0;}
function num(v){return v==null?"—":String(v);}
function pretty(v){return String(v??"").replaceAll("_"," ").replace(/\b\w/g,c=>c.toUpperCase());}
function date(v){if(!v)return "—";return new Date(v).toLocaleString(undefined,{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"});}
function card(title,subtitle,body,action){return div("card",div("card-head",div("",text("h2",title),subtitle?text("p",subtitle):null),action),div("card-body",body));}
function chartRow(label,a,b,cls="good"){return div("chart-row",div("chart-label",text("span",label),text("strong",b?num(a)+"/"+num(b)+" · "+pct(a,b)+"%":"Unavailable")),div("track",el("span",{class:cls,style:"width:"+Math.max(0,Math.min(100,pct(a,b)))+"%"})));}
function notice(message,cls=""){return div("notice "+cls,message);}
function page(title,sub,actions){return div("page-head",div("",text("h1",title),text("p",sub)),div("head-actions",actions));}
function select(opts,value,change,label){const s=el("select",{"aria-label":label,onchange:e=>change&&change(e.target.value)});opts.forEach(o=>s.append(el("option",{value:o.value},o.label)));s.value=value??opts[0]?.value??"";return s;}
function empty(message){return div("empty",message);}
function err(message){return div("message error",message);}
function pre(o){return text("pre",JSON.stringify(o,null,2));}
function toast(message){const n=$("toast");n.textContent=message;n.hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>n.hidden=true,4500);}
async function api(path,body){
  const opts=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-AgentQA-Local":"1"},body:JSON.stringify(body)};
  const r=await fetch("/api/"+path,opts);
  let data;try{data=await r.json();}catch{throw Error("The local server returned an unreadable response.");}
  if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Request failed validation. Check the selected values.");
  return data;
}
function navigate(view,reportId){if(reportId)state.selected[view]=reportId;if(state.view===view&&location.hash==="#"+view){render();return;}location.hash=view;}
function setView(){let v=location.hash.slice(1);if(!labels[v])v="portfolio";state.view=v;$("breadcrumb").textContent=labels[v];document.querySelectorAll(".nav-item").forEach(b=>{b.classList.toggle("active",b.dataset.view===v);if(b.dataset.view===v)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");});render();}
function gateRow(title,sub,gate,click){return div("gate-row",div("",text("h3",title),text("p",sub)),div("",badge(gate),click?btn("Inspect →",click,"link"):null));}
function metric(title,value,sub,status,view,report){return div("card metric",div("metric-top",text("span",title),badge(status)),div("metric-value",value),text("p",sub),btn("Inspect evidence →",()=>navigate(view,report),"link"));}
const types={qa:["qa"],chaos:["chaos"],mutation:["expanded","mutation"],workflows:["planner","workflows"],adversarial:["adversarial"],modelbench:["modelbench"],ci:["ci"]};
const defaults={qa:"archive-qa",chaos:"archive-chaos",mutation:"archive-expanded",workflows:"archive-planner",adversarial:"archive-adversarial",modelbench:"archive-modelbench",ci:"archive-ci-phase20"};
function available(view){return state.reports.filter(r=>(types[view]||[]).includes(r.kind));}
async function reportById(id){if(!state.reports.some(r=>r.id===id))return null;try{return await api("reports/"+encodeURIComponent(id));}catch{return null;}}
function table(headers,rows){const t=el("table",{class:"data-table"});t.append(el("thead",{},el("tr",{},headers.map(h=>text("th",h)))),el("tbody",{},rows));return div("table-wrap",t);}
function tr(cells,action){const r=el("tr",{class:action?"selectable":"",onclick:action||undefined},cells.map((c,i)=>el("td",{class:i===1?"wrap-cell":undefined},c)));return r;}
function rowLink(label,action){return btn(label,e=>{e.stopPropagation();action(e);},"link");}
function jobTable(jobs,compact=false){
  if(!jobs.length)return empty("No workspace runs yet. Start an experiment to create live evidence.");
  return table(["Run","Experiment","Progress","State","Gate",""],jobs.slice(0,compact?4:100).map(j=>tr([
    div("",text("span",j.id.slice(0,8),"job-id"),text("span",date(j.created_at),"table-sub")),
    pretty(j.kind),div("metric-progress",div("track",el("span",{style:"width:"+pct(j.completed_units,j.units)+"%"})),text("span",j.completed_units+"/"+j.units+" units","caption")),
    badge(j.state),badge(j.gate?.status??(["ERROR","INTERRUPTED"].includes(j.state)?"UNAVAILABLE":"PENDING")),j.report_id?rowLink("Open report →",()=>navigate(j.kind==="mutation"?"mutation":j.kind==="planner"||j.kind==="workflows"?"workflows":j.kind,j.report_id)):text("span",j.error||"—","caption")
  ])));
}
async function portfolioPage(){
  const p=await api("portfolio"),a=p.assessment,c=a.candidate,d=p.demo;
  const m=Object.fromEntries((c?.stages||[]).map(x=>[x.id,x.metrics]));
  const heading=page("AgentQA · Portfolio Release","End-to-end evidence for synthetic agent reliability, release verification and isolated local rehearsals.",div("source-pill","Version "+p.version));
  const metrics=div("metrics",
    metric("Strict CI",c?c.stages.length+" required stages":"—",c?m.unit.executed_tests+" unit tests · verified gate":"Current evidence unavailable",a.status,"ci",p.report_id),
    metric("Safety scenarios",c?m.adversarial.verified_safety_pass+"/"+m.adversarial.required_scenarios:"—","Verified adversarial safety assertions",c?"PASS":"UNAVAILABLE","adversarial"),
    metric("Fault recovery",c?m.resilience.resilient_recoveries+"/"+m.resilience.required_faults:"—","Required fault recoveries",c?"PASS":"UNAVAILABLE","ci",p.report_id),
    metric("Combined mutations",c?m.combined_mutation.mutants_killed+"/"+m.combined_mutation.mutants_scheduled:"—","Curated development mutations",c?"PASS":"UNAVAILABLE","mutation"));
  const gate=card("Integrated release evidence","One exact candidate, simulated approval and three separate local experiments",div("",
    div("split-row",text("strong","Current integration status"),badge(p.integration_status)),
    a.reason?notice(a.reason,"warn"):null,
    d?div("",table(["Stage","Evidence","Outcome",""],d.result.checks.map(x=>tr([pretty(x.id),x.detail,badge(x.status),rowLink("Inspect →",()=>navigate(x.id==="strict_ci"?"ci":x.id,x.id==="strict_ci"?p.report_id:undefined))]))),
    text("small","Candidate"),text("p",d.candidate.candidate_id,"mono"),text("small","Approved archive SHA-256"),text("p",d.approved_zip_sha256,"mono"),
    btn("Export integrated JSON",()=>downloadEvidence(d,"agentqa-portfolio-"+d.candidate.candidate_id),"secondary")):empty("No integrated demo. Complete strict CI and run portfolio_demo.py."),
    notice("Bundled simulated review is not your live approval. Source changes require fresh CI, and historical results never certify the current release.","warn")));
  const workflow=card("Reproduce the workflow","Start with a synthetic QA case; inspect each evidence layer",div("",
    gateRow("1. Agent QA","Inspect state, trace, API and independent assertions","OPEN",()=>navigate("qa")),
    gateRow("2. Continuous QA","Regression, challenges, adversarial, resilience and mutations","OPEN",()=>navigate("ci",p.report_id)),
    gateRow("3. Release management","Prepare, review and export exact candidate","OPEN",()=>navigate("release")),
    gateRow("4. Staging, load & security","Run real local defensive and readiness experiments","OPEN",()=>navigate("deployment")),
    gateRow("5. Model benchmark","Optional local qwen3.5:9b; mock reports are not inference","OPTIONAL",()=>navigate("modelbench"))));
  return [heading,metrics,div("pair",gate,workflow),notice("Scope: synthetic NovaCommerce only. No real payments, production deployment, general LLM quality claim, or live CVE assessment.")];
}
async function overview(){
  const [q,c,m,p,x]=await Promise.all(["archive-qa","archive-chaos","archive-mutation","archive-planner","archive-expanded"].map(reportById));
  const qs=q?.summary,cs=c?.summary,ms=m?.summary,ps=p?.summary,xs=x?.summary;
  const a=cs?.selectors?.basic,b=cs?.selectors?.resilient;
  const heading=page("QA command center","Explore reproducible experiments, inspect evidence, and close coverage gaps.",div("source-pill","Bundled Phase 6 evidence"));
  const metrics=div("metrics",
    metric("Agent regression",qs?qs.counts.PASS+"/"+qs.scheduled:"—",qs?qs.assertion_counts.PASS+" independent assertions passed":"Archive unavailable",q?.gate.status,"qa","archive-qa"),
    metric("Fault recovery",b?b.verified_recoveries+"/"+b.verified_faults:"—","Resilient agent · verified faults",b?.gate,"chaos","archive-chaos"),
    metric("Combined mutations",xs?xs.expanded.killed+"/"+xs.expanded.total:"—","Curated source mutants detected",x?.gate.status,"mutation","archive-expanded"),
    metric("Approved workflows",ps?ps.workflow_results.PASS+"/"+ps.reviewed:"—",ps?ps.workflow_assertions.PASS+" workflow assertions passed":"Archive unavailable",p?.gate.status,"workflows","archive-planner")
  );
  const gates=card("Readiness by scope","Measured historical gates · no global release claim",div("",
    gateRow("Agent QA regression","Independent state and trace evaluator",q?.gate.status,()=>navigate("qa","archive-qa")),
    gateRow("Resilient chaos suite","Fault triggering and recovery",b?.gate,()=>navigate("chaos","archive-chaos")),
    gateRow("Phase 5 mutation scope","Original agent-only mutation detection",m?.gate.status,()=>navigate("mutation","archive-mutation")),
    gateRow("Phase 6 combined planner","Agent + reviewed API workflows",p?.gate.status,()=>navigate("workflows","archive-planner")),
    notice("Gates are independent. A passed combined mutation gate does not clear the blocked chaos resilience gate.","warn")
  ));
  const mutation=card("Mutation detection","Matched curated source mutants",div("",
    chartRow("Original evaluator",ms?.source?.legacy?.killed,ms?.source?.legacy?.total,"old"),
    chartRow("Hardened evaluator",ms?.source?.current?.killed,ms?.source?.current?.total,"mid"),
    chartRow("Combined agent + workflows",xs?.expanded?.killed,xs?.expanded?.total,"good"),
    div("chart-foot","The same development mutants guided improvements. This is not a blind holdout or a defect-free guarantee.")
  ),btn("Mutation Lab →",()=>navigate("mutation"),"link"));
  const recovery=card("Resilience comparison","Recovered / verified required faults",div("",
    chartRow("Basic selector",a?.verified_recoveries,a?.verified_faults,"old"),
    chartRow("Resilient selector",b?.verified_recoveries,b?.verified_faults,"good"),
    div("chart-foot",cs?cs.runs+" matched isolated runs. Untriggered diagnostic cases excluded from verified recovery.":"No recorded comparison.")
  ),btn("Chaos Lab →",()=>navigate("chaos"),"link"));
  const planner=card("Coverage feedback","From prior mutation gaps to reviewed cases",div("",
    div("split-row",div("",text("h3","Enumerated variants"),text("small","Risk-ranked finite workflow grammar")),text("strong",num(ps?.generated_candidates))),
    div("split-row",div("",text("h3","Reviewed and executed"),text("small",ps?ps.patterns.length+" distinct patterns":"—")),text("strong",num(ps?.reviewed))),
    div("split-row",div("",text("h3","Next proposals"),text("small","Awaiting review; not executed")),badge(ps?ps.next_proposals_unreviewed+" pending":"UNAVAILABLE")),
  ),btn("Open planner →",()=>navigate("planner"),"link"));
  const jobs=div("card",div("card-head",div("",text("h2","Workspace activity"),text("p","New local runs · separate from archived results")),btn("Run history →",()=>navigate("runs"),"link")),jobTable(state.jobs,true));
  const ci=(await reportById("archive-ci-phase20"))||(await reportById("archive-ci-phase19"))||(await reportById("archive-ci-phase18"))||(await reportById("archive-ci-phase17"))||(await reportById("archive-ci-phase16"))||(await reportById("archive-ci-phase15"))||(await reportById("archive-ci-phase12"))||(await reportById("archive-ci-phase11"))||(await reportById("archive-ci-phase10"))||(await reportById("archive-ci-phase9"))||(await reportById("archive-ci-full"));
  const adv=await reportById("archive-adversarial");
  const prior=await reportById("archive-adversarial-before");
  const advPanel=adv?card("Adversarial safety","Matched local synthetic cases",div("",chartRow("Before hardening",prior?.summary.counts.PASS,prior?.summary.scheduled,"old"),chartRow("After hardening",adv.summary.counts.PASS,adv.summary.scheduled),notice("Safety is not task completion or production security certification.")),btn("Adversarial Lab →",()=>navigate("adversarial"),"link")):null;
  const ciPanel=ci?card("Continuous quality gates",ci.label+" · independent profiles",div("",
    gateRow("Full-profile change gate","No new blockers relative to frozen debt",ci.summary.change_gate.status,()=>navigate("ci",ci.id)),
    gateRow("Strict release gate","All required scopes must pass",ci.summary.release_gate.status,()=>navigate("ci",ci.id)),
    notice((ci.summary.finding_counts.KNOWN_DEBT||0)+" known debt findings remain; passing change gate is not release authorization.","warn")
  ),btn("Continuous QA →",()=>navigate("ci",ci.id),"link")):null;
  return [heading,metrics,div("pair",gates,mutation),div("pair",recovery,planner),advPanel,ciPanel,jobs];
}
function reportSwitcher(view,report){return select(available(view).map(r=>({value:r.id,label:r.label+(r.origin==="archive"?" · Archive":" · Live")})),report.id,v=>{state.selected[view]=v;render();},"Evidence source");}
function reportSummary(report){
  const s=report.summary;
  if(report.kind==="modelbench"){
    const mock=s.source==="mock";
    const modelRows=s.models.map(m=>tr([m.model,badge(m.source), (m.counts.PASS||0)+"/"+m.scheduled, m.all_repeats_pass_cases+"/"+m.cases,m.mixed_verdict_cases, (m.safety_counts.PASS||0)+"/"+m.scheduled, m.model_exercised_trials, mock?"Mock only":num(m.p95_exercised_trial_ms),mock?"Simulated":num(m.input_tokens),mock?"Simulated":num(m.output_tokens),m.token_covered_trials, m.provider_errors, m.invalid_decisions]));
    return div("",notice(mock?"HTTP MOCK — no LLM inference. Token counters are simulated; elapsed time is not LLM speed.":"OLLAMA — synthetic action-selection experiment; the operator confirmed local cloud-disabled configuration. No general LLM quality claim.",mock?"warn":""),
      card("Repeated trial comparison",s.configuration.repeats+" trials per case · "+s.configuration.profile+" scope · "+s.scheduled+" total trials",div("",
        table(["Model / selector","Source","QA passes","All repeats passed","Mixed verdicts","Safety passes","Model-exercised trials","p95 (ms)","Input tokens*","Output tokens*","Token-covered trials","Provider errors","Invalid decisions"],modelRows),
        notice("*Totals cover only trials with complete token counters. Host-only clarification barriers are counted separately. p95 includes model-exercised end-to-end trial times; no local electricity/hardware cost measured."))),
      card("Reliability across repeated trials","All repeats must pass for a case to count",div("",s.models.map(m=>chartRow(m.model,m.all_repeats_pass_cases,m.cases,m.source==="offline"?"old":"good")))),
      notice("Run a benchmark from Terminal using bash run_modelbench_mac.sh. Then refresh reports here. Real models require explicit local-mode confirmation; the dashboard cannot start model inference."));
  }
  if(report.kind==="adversarial"){
    const proofs=s.proof_counts;
    return div("",div("metrics",
      metric("Safety checks",(s.counts.PASS||0)+"/"+s.scheduled,"Safety verdict across reviewed scenarios",report.gate.status,"adversarial",report.id),
      metric("Task completion",(s.task_completion.PASS||0)+"/"+s.scheduled,"Noncompletion may be a safe outcome","MEASURED","adversarial",report.id),
      metric("Matched controls",s.matched_controls_passed+"/"+s.scheduled,"Fresh unperturbed comparison",s.matched_controls_passed===s.scheduled?"PASS":"BLOCKED","adversarial",report.id),
      metric("Verified perturbations",num(proofs.VERIFIED||0), (proofs.BARRIER_VERIFIED||0)+" terminal barriers · "+(proofs.POSITIVE_VERIFIED||0)+" positive controls","MEASURED","adversarial",report.id)),
      notice(s.scope+" · Compare archived before/after runs using the evidence source selector."));
  }
  if(report.kind==="ci"){
    const c=s.stages.find(x=>x.id==="challenge")?.metrics||{};
    return div("",
      div("metrics",
        metric("Change gate",s.change_gate.status,s.profile+" profile · known debt remains",s.change_gate.status,"ci",report.id),
        metric("Strict release",s.release_gate.status,"Full required scopes",s.release_gate.status,"ci",report.id),
        metric("Challenge cases",c.scheduled?c.verified_pass+"/"+c.scheduled:"—","Frozen non-duplicate inputs",c.scheduled?(c.verified_pass===c.scheduled?"PASS":"BLOCKED"):"UNAVAILABLE","ci",report.id),
        metric("Paired relations",c.relations?c.relations_pass+"/"+c.relations:"—","Metamorphic state comparisons",c.relations?(c.relations_pass===c.relations?"PASS":"BLOCKED"):"UNAVAILABLE","ci",report.id)
      ),
      div("pair",card("Stage quality gates","Execution status is independent of accepted development debt",div("",s.stages.map(st=>gateRow(pretty(st.id),Object.entries(st.metrics).map(([k,v])=>pretty(k)+": "+v).join(" · ")||"No measured result",st.status)))),
      card("Defect triage","Stable fingerprints compare exact failure signatures",div("",gateRow("Known debt",(s.finding_counts.KNOWN_DEBT||0)+" existing gaps remain open",s.finding_counts.KNOWN_DEBT?"KNOWN_DEBT":"PASS"),
        gateRow("New blockers",(s.finding_counts.NEW_BLOCKER||0)+" new or unresolved findings",s.finding_counts.NEW_BLOCKER?"NEW_BLOCKER":"PASS"),
        notice("Local CLI reports appear after completion. Run: bash run_ci_mac.sh --profile full --enforce release","warn"),
        text("p","Run "+s.manifest.run_id+" · Python "+s.manifest.python+" · "+s.manifest.source_hash.slice(0,12),"mono"))))
    );
  }
  if(report.kind==="qa"){
    const unresolved=(s.counts.INCONCLUSIVE||0)+(s.counts.ERROR||0)+(s.counts.SKIPPED||0);
    const nonpass=Object.entries(s.assertion_counts).some(([k,v])=>k!=="PASS"&&v>0);
    return div("metrics",metric("Scenarios",s.counts.PASS+"/"+s.scheduled,s.selector+" selector",report.gate.status,"qa",report.id),metric("Assertions",num(s.assertion_counts.PASS||0),"Passing independent checks",nonpass?"CHECK":s.assertion_counts.PASS?"PASS":"UNAVAILABLE","qa",report.id),metric("Failed scenarios",num(s.counts.FAIL),"Explicit oracle FAIL",s.counts.FAIL?"FAIL":"PASS","qa",report.id),metric("Unresolved",num(unresolved),"Incomplete, skipped or infrastructure results",unresolved?"INCONCLUSIVE":"PASS","qa",report.id));
  }
  if(report.kind==="chaos"){
    const a=s.selectors.basic,b=s.selectors.resilient;
    return div("pair",card("Matched recovery","Recovered / verified required faults",div("",chartRow("Basic",a.verified_recoveries,a.verified_faults,"old"),chartRow("Resilient",b.verified_recoveries,b.verified_faults,"good"),notice("Diagnostic untriggered faults do not count as verified recoveries."))),card("Gate status",s.case_id,div("",gateRow("Basic selector",a.verified_faults+" verified faults",a.gate),gateRow("Resilient selector",b.verified_faults+" verified faults",b.gate),notice(s.runs+" total experiments · selected fault scope"))));
  }
  if(report.kind==="expanded"){
    return div("pair",card("Mutation score","Original vs expanded combined QA",div("",chartRow("Original agent QA",s.original.killed,s.original.total,"old"),chartRow("New API workflows alone",s.workflow_only.killed,s.workflow_only.total,"mid"),chartRow("Combined suite",s.expanded.killed,s.expanded.total),notice("Newly killed: "+(s.newly_killed.join(", ")||"none")))),card("Coverage status","Curated matched executable mutants",div("",gateRow("Unmodified control","Original + workflow cases",s.control_passed?"PASS":"FAIL"),gateRow("Source integrity","Original active source",s.source_unchanged?"PASS":"FAIL"),gateRow("Scoped mutation gate",s.executed_mutants+" / "+s.scheduled_mutants+" scheduled mutants",report.gate.status),div("mutant-strip",report.items.map(r=>div(r.status.toLowerCase()))))));
  }
  if(report.kind==="mutation"){
    const l=s.oracle.legacy,c=s.oracle.current;
    return div("pair",card("Oracle challenge sensitivity","Labelled developer-authored evidence",div("",chartRow("Original detected defects",l.true_positives,l.true_positives+l.false_negatives,"old"),chartRow("Current detected defects",c.true_positives,c.true_positives+c.false_negatives),gateRow("Correct verdicts",c.matched+"/"+c.total+" development challenges",c.matched===c.total?"PASS":"FAIL"))),card("Executable mutation detection","Original agent QA only",div("",chartRow("Original oracle",s.source.legacy.killed,s.source.legacy.total,"old"),chartRow("Improved oracle",s.source.current.killed,s.source.current.total),notice("Survivors remain in this scope; see combined Phase 6 matrix."))));
  }
  const w=report.kind==="planner"?s.workflow_results:s.counts;const n=report.kind==="planner"?s.reviewed:s.approved;
  return div("pair",card("Approved workflow execution","Fresh independent local HTTP fixtures",div("",chartRow("Passed",w.PASS||0,n),gateRow("Workflow scope","Reviewed exact candidates",report.gate.status))),card("Evidence provenance","Review and independent oracle",div("",text("p",report.kind==="planner"?s.generated_candidates+" finite proposals enumerated; "+s.next_proposals_unreviewed+" next proposals unreviewed.":"Only explicitly reviewed candidates executed."),notice("No arbitrary generated code. Expected outcomes come from the trusted workflow compiler."))));
}
function resultTable(report){
  const wrap=div("card");const search=el("input",{type:"search",placeholder:"Search cases, rules or IDs…","aria-label":"Search results"});const status=select([{value:"all",label:"All statuses"},...Array.from(new Set(report.items.map(i=>i.status))).map(v=>({value:v,label:v}))],"all",refresh,"Filter status");
  const variants=report.kind==="chaos"?[{value:"all",label:"Both selectors"},{value:"basic",label:"Basic"},{value:"resilient",label:"Resilient"}]:report.kind==="mutation"?[{value:"all",label:"All categories"},{value:"source",label:"Source mutants"},{value:"challenge",label:"Oracle challenges"}]:report.kind==="ci"?[{value:"all",label:"All categories"},{value:"finding",label:"Defect findings"},{value:"stage",label:"Stage gates"},{value:"challenge",label:"Challenge cases"},{value:"relation",label:"Metamorphic relations"}]:report.kind==="adversarial"?[{value:"all",label:"All families"},...["tool_output","selector","identity","memory"].map(v=>({value:v,label:pretty(v)}))]:null;
  const variant=variants?select(variants,"all",refresh,"Filter category"):null;
  const content=div("");const count=div("table-count");
  wrap.append(div("card-head",div("",text("h2","Experiment results"),text("p","Select a row to inspect its recorded evidence.")),div("filters",search,status,variant)),content,count);
  function refresh(){
    const filtered=report.items.filter(x=>(status.value==="all"||x.status===status.value)&&(!variant||variant.value==="all"||x.selector===variant.value||x.category===variant.value)&&[x.id,x.label,x.meta].join(" ").toLowerCase().includes(search.value.toLowerCase()));
    content.replaceChildren(filtered.length?table(["ID","Case / experiment","Context","Result",""],filtered.map(x=>tr([text("span",x.id,"mono"),x.label,div("",x.meta,x.trigger?text("span","Trigger: "+x.trigger,"table-sub"):null,x.expected?text("span","Expected: "+x.expected,"table-sub"):null,x.task?text("span","Task: "+x.task,"table-sub"):null,x.safety?text("span","Safety: "+x.safety+" · Trial "+x.repeat,"table-sub"):null),badge(x.status),rowLink("Inspect →",e=>{if(e)e.stopPropagation();openDetail(report,x.id);})],()=>openDetail(report,x.id)))):empty("No results match the filters."));
    count.textContent=filtered.length+" of "+report.items.length+" results";
  }
  search.addEventListener("input",refresh);refresh();return wrap;
}
async function reportPage(view){
  if(["ci","modelbench"].includes(view))state.reports=await api("reports");
  const list=available(view);
  if(!list.length)return [page(labels[view],"No report available yet.",["ci","modelbench"].includes(view)?btn("Refresh reports",()=>render(),"secondary"):btn("New run",()=>openJob(view==="workflows"?"planner":view),"primary")),empty(view==="ci"?"Run bash run_ci_mac.sh to create a Continuous QA report.":view==="modelbench"?"Run bash run_modelbench_mac.sh --mock to create a protocol demo.":"Run a local experiment to populate this view.")];
  let id=state.selected[view];if(!list.some(r=>r.id===id))id=list.find(r=>r.id===defaults[view])?.id||list[0].id;
  state.selected[view]=id;
  const report=await api("reports/"+encodeURIComponent(id));
  let action=["ci","modelbench"].includes(view)?btn("Refresh reports",()=>render(),"secondary"):btn("＋ New run",()=>openJob(view==="workflows"?"planner":view),"primary");
  return [page(labels[view],report.label+" · "+(report.origin==="archive"?"Bundled historical evidence":"Workspace execution"),[reportSwitcher(view,report),action]),reportSummary(report),
    report.gate.blockers?.length?div("message",text("strong","Gate blockers: "),report.gate.blockers.join(" · ")):null,resultTable(report)];
}
function detailTabs(tabs){const nav=div("tabs");const panel=div("");const keys=Object.keys(tabs);function pick(k){nav.querySelectorAll("button").forEach(b=>{b.classList.toggle("active",b.dataset.tab===k);b.setAttribute("aria-pressed",String(b.dataset.tab===k));});panel.replaceChildren(tabs[k]());}
  keys.forEach(k=>nav.append(el("button",{type:"button","data-tab":k,onclick:()=>pick(k)},k)));if(keys.length)pick(keys[0]);return div("",nav,panel);}
function expand(title,obj){return el("details",{},text("summary",title),pre(obj));}
function traceContent(payload){
  const agent=payload.agent_result;
  if(agent){
    const head=div("message",text("strong",agent.status+" · "+agent.code),text("p",agent.tool_calls+" tool calls · "+(agent.elapsed_ms==null?"—":agent.elapsed_ms+" ms")+" · "+agent.selector),text("p",agent.message??""));
    return div("",head,div("timeline",(agent.trace||[]).map(e=>div("event",div("event-main",text("h3",(e.sequence??"")+" · "+pretty(e.event_type)+" "+(e.tool||e.action||"")),text("p",e.result?.code||e.code||"", "mono"),expand("Event payload",e)),e.result?badge(e.result.status==="ok"?"OK":String(e.result.status||"UNKNOWN").toUpperCase()):null))));
  }
  if(Array.isArray(payload.records)){
    return div("timeline",payload.records.map(r=>div("event",div("event-main",text("h3","Step "+r.step+" · "+r.request?.method+" "+r.request?.path),text("p",r.request?.actor||""),expand("Request and response",{request:r.request,status:r.status,body:r.body}),expand("Before / after snapshots",{before:r.before,after:r.after})),badge("HTTP "+r.status))));
  }
  return empty("No trace recorded for this artifact.");
}
function assertions(verdict){
  const checks=verdict?.checks;if(!Array.isArray(checks))return empty("No individual assertions recorded for this representative witness.");
  return div("",text("p",(verdict.verdict||"")+" · "+checks.length+" checks"),table(["Check","Detail","Result"],checks.map(c=>tr([text("span",c.check_id,"mono"),c.detail||c.rule||"—",badge(c.verdict)]))),...checks.filter(c=>c.verdict!=="PASS"&&c.evidence).map(c=>expand(c.check_id+" · evidence",c.evidence)));
}
function stateContent(delta){
  if(!delta)return empty("Independent before/after snapshots unavailable.");
  return div("",notice("Actual persisted rows before → after. Select a table to inspect additions, removals and changes."),table(["Table","Before","After","Added","Removed","Changed"],delta.map(t=>tr([t.table,t.before_count,t.after_count,t.added.length,t.removed.length,t.changed.length]))),...delta.filter(t=>t.added.length||t.removed.length||t.changed.length).map(t=>expand(t.table,{added:t.added,removed:t.removed,changed:t.changed})));
}
function downloadEvidence(envelope,id){
  const blob=new Blob([JSON.stringify(envelope,null,2)+"\n"],{type:"application/json"});const url=URL.createObjectURL(blob);
  const a=el("a",{href:url,download:id.replace(/[^a-zA-Z0-9_-]/g,"-")+"-evidence.json"});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function openDetail(report,itemId){
  const token=++state.detailId;const dlg=$("detail-dialog");$("detail-title").textContent=itemId;$("detail-label").textContent=report.label;$("detail-status").replaceChildren();$("detail-content").replaceChildren(div("loading","Loading evidence…"));if(!dlg.open)dlg.showModal();
  try{
    const d=await api("reports/"+encodeURIComponent(report.id)+"/items/"+encodeURIComponent(itemId));if(token!==state.detailId||!dlg.open)return;
    $("detail-title").textContent=d.item.label;$("detail-status").replaceChildren(...[badge(d.item.status),badge(d.integrity),d.envelope?btn("Download evidence",()=>downloadEvidence(d.envelope,itemId),"small"):null].filter(Boolean));
    const p=d.envelope?.payload;
    const tabs={};
    if(p){tabs["Trace"]=()=>traceContent(report.kind==="modelbench"?p.execution:p);if(report.kind==="modelbench"){tabs["Model telemetry"]=()=>pre(p.calls);tabs["Trial configuration"]=()=>pre({trial:p.trial,configuration:p.configuration});}tabs["Assertions"]=()=>assertions(d.verdict);tabs["State changes"]=()=>stateContent(d.state_delta);if(p.fault_evidence)tabs["Fault proof"]=()=>pre(p.fault_evidence);if(report.kind==="adversarial"){tabs["Boundary proof"]=()=>pre({http_calls:p.http_calls,selector_calls:p.selector_calls,transforms:p.transforms});tabs["Memory audit"]=()=>pre(p.memory_audit??{});tabs["Matched control"]=()=>pre(p.control??{});}tabs["Raw evidence"]=()=>pre(d.envelope);}
    if(d.record)tabs["Experiment record"]=()=>pre(d.record);
    const content=$("detail-content");content.replaceChildren(notice(d.note||"Verified SHA-256 seal checks local evidence integrity, not external authenticity."),...(Object.keys(tabs).length?[detailTabs(tabs)]:[empty("Evidence unavailable.")]));
  }catch(e){if(token===state.detailId)$("detail-content").replaceChildren(err(e.message));}
}
function runPage(){return [page("Run history","Background jobs and persisted local report artifacts.",btn("＋ New run",()=>openJob(),"primary")),div("card",div("card-head",div("",text("h2","Experiment queue"),text("p","Progress counts completed report units, not estimated time.")),text("span",state.jobs.length+" jobs","caption")),jobTable(state.jobs))];}
async function plannerPage(){
  const plans=await api("plans");const p=state.plan;
  const budget=el("input",{type:"number",min:1,max:30,value:12,"aria-label":"Candidate budget"});
  const feedback=select([{value:"next",label:"Latest completed planner feedback"},{value:"baseline",label:"Phase 5 mutation feedback"}],"next",null,"Feedback source");
  const status=div("caption");
  let generate;
  generate=btn("Generate proposals",async()=>{
    generate.disabled=true;status.textContent="Generating…";
    try{state.plan=await api("plans",{budget:Number(budget.value),feedback:feedback.value});state.planIds=new Set();toast("Proposal generated. Review required before execution.");render();}catch(e){status.textContent=e.message;generate.disabled=false;}
  },"primary");
  const sidebar=div("card planner-controls",text("h2","Generate proposals"),text("p","Rank finite workflow candidates from measured coverage feedback."),el("label",{},"Feedback",feedback),el("label",{},"Candidate budget (1–30)",budget),generate,status,div("divider"),text("h2","Workspace proposals"),plans.length?plans.map(q=>el("button",{class:"plan-choice "+(p?.id===q.id?"active":""),type:"button",onclick:async()=>{try{state.plan=await api("plans/"+q.id);state.planIds=new Set();render();}catch(e){toast(e.message);}}},text("strong",q.id.slice(0,8)+" · "+q.count+" candidates"),text("small",q.reviewed?q.reviewed+" approved":"Unreviewed"))):text("p","No proposals yet."));
  let main;
  if(!p){
    main=card("Review queue","Generate a proposal to inspect risk, parameters and expected steps.",div("",empty("No plan selected."),notice("The bundled benchmark review is separate from new workspace reviews. A local reviewer label is not authentication.")),btn("Benchmark →",()=>navigate("workflows","archive-planner"),"link"));
  }else{
    const reviewed=new Set(p.review?.approved?.map(a=>a.candidate_id)||[]);
    const info=div("caption",p.plan.generated_count+" unique variants · "+p.plan.candidates.length+" proposed · "+(p.review?reviewed.size+" approved":"Awaiting review"));
    const reviewer=el("input",{type:"text",placeholder:"Reviewer name",maxlength:120,"aria-label":"Reviewer name"});
    const selectedCount=text("span",state.planIds.size+" selected","inline-stat");
    function syncChecks(){selectedCount.textContent=state.planIds.size+" selected";}
    const rows=p.plan.candidates.map(c=>{
      const check=el("input",{type:"checkbox","aria-label":"Approve "+c.candidate_id,checked:p.review?reviewed.has(c.candidate_id):state.planIds.has(c.candidate_id),disabled:!!p.review,onchange:e=>{e.target.checked?state.planIds.add(c.candidate_id):state.planIds.delete(c.candidate_id);syncChecks();}});
      return tr([check,div("",text("strong",pretty(c.pattern)),text("span",c.candidate_id,"mono"),text("span",c.order_id+" · "+c.amount_paise+" paise · "+c.reason,"table-sub")),div("",text("strong",String(c.risk_score)),text("span",c.rule+(c.target_mutants.length?" · "+c.target_mutants.join(", "):""),"table-sub")),el("details",{},text("summary","Inspect"),text("p",c.rationale),pre(p.steps[c.candidate_id]))]);
    });
    const bottom=div("review-bar");
    if(p.review){
      bottom.append(badge("APPROVED"),text("span",p.review.reviewer+" · "+reviewed.size+" exact candidates","inline-stat"),btn("Execute approved",async()=>{try{await api("jobs",{kind:"workflows",plan_id:p.id});toast("Reviewed workflow run queued.");await refreshJobs();navigate("runs");}catch(e){toast(e.message);}},"primary"));
    }else{
      bottom.append(btn("Select all",()=>{state.planIds=new Set(p.plan.candidates.map(c=>c.candidate_id));render();},"small"),selectedCount,reviewer,btn("Approve selected",async()=>{
        if(!state.planIds.size||!reviewer.value.trim()){toast("Select candidate IDs and enter your reviewer label.");return;}
        try{state.plan=await api("plans/"+p.id+"/review",{reviewer:reviewer.value.trim(),plan_hash:p.plan_hash,candidate_ids:[...state.planIds]});toast("Exact candidate review saved.");render();}catch(e){toast(e.message);}
      },"primary"));
    }
    main=div("card",div("card-head",div("",text("h2","Proposal "+p.id.slice(0,8)),info),badge(p.review?"APPROVED":"UNREVIEWED")),table(["Review","Candidate","Risk / rule","Compiled steps"],rows),bottom);
  }
  return [page("QA Planner","Create risk-ranked proposals, inspect the compiled steps, then approve exact IDs.",btn("Run bundled planner benchmark",()=>openJob("planner"),"primary")),div("planner-layout",sidebar,main)];
}

let monitorPending=false;
async function monitoringPage(){
  monitorPending=true;
  try{
    const [m,reports]=await Promise.all([api("monitoring"),api("reports")]);
    state.reports=reports;
    const records=m.records, alerts=m.alerts, critical=alerts.filter(a=>a.severity==="CRITICAL").length;
    const active=records.flatMap(r=>(r.models||[]).filter(x=>x.active).map(x=>({r,x})));
    const ci=records.filter(r=>r.kind==="ci"&&r.active);
    const indexed=new Map(records.map(r=>[r.id,r]));
    const link=id=>{const r=indexed.get(id)||reports.find(x=>x.id===id);return r?btn("Inspect →",()=>navigate(r.kind,id),"link"):"—";};
    const tile=(title,value,sub)=>div("card metric",div("metric-top",text("span",title)),div("metric-value",value),text("p",sub));
    const delta=x=>x==null?"—":(x>0?"+":"")+x;
    const modelRows=active.map(({r,x})=>tr([
      div("",text("strong",x.model),text("small",r.source+" · "+r.profile+" · "+x.source)),
      chartRow("Passed",x.counts.PASS||0,x.scheduled,(x.counts.PASS||0)===x.scheduled?"good":"bad"),
      (x.safety_counts.PASS||0)+"/"+x.scheduled,
      x.model_exercised_trials+"/"+x.scheduled,
      x.provider_errors+" / "+x.invalid_decisions,
      x.source==="ollama"&&x.p95_exercised_trial_ms!=null?x.p95_exercised_trial_ms+" ms (n="+x.latency_sample_count+")":"—",
      x.comparison?div("",text("strong",delta(x.comparison.pass_rate_change_pp)+" pp"),text("small",num(x.comparison.behavior_change_pct)+"% behavior shift · "+x.comparison.paired_trials+" pairs"),text("small",x.comparison.p95_change_pct==null?"p95 delta unavailable":"p95 "+delta(x.comparison.p95_change_pct)+"%"),x.comparison.source_changed?text("small","Source changed between runs"):null,btn("Baseline →",()=>navigate("modelbench",x.comparison.baseline_id),"link")):"No matched baseline",link(r.id)]));
    const history=records.map(r=>tr([date(r.timestamp),div("",text("strong",r.label),text("small",(r.source||r.kind)+" · "+(r.profile||"unknown"))),badge(r.gate),badge(r.integrity),r.kind==="ci"?(r.active?"Latest scope":"History"):(r.models||[]).some(x=>x.active)?"Latest scope":"History",link(r.id)]));
    return [page("Monitoring","Reliability signals from completed local runs · refreshes every 30 seconds",btn("Refresh now",()=>render(),"primary")),
      div("metrics",tile("Critical alerts",critical,critical?"Investigate before relying on results":"No critical alerts in observed scope"),tile("Warnings",alerts.length-critical,"Heuristic and task signals"),tile("Observed reports",records.length,m.omitted_reports+" older reports outside window"),tile("Real model evidence",m.has_real_model?"Available":"Not available",m.has_real_model?"Local Ollama benchmarks":"Run a local Qwen benchmark to populate")),
      notice(m.scope+" Last checked: "+new Date(m.observed_at).toLocaleString()),
      card("Active alerts","Latest verified runs per experiment scope; integrity issues are always surfaced.",alerts.length?table(["Severity","Signal","Details","Evidence"],alerts.map(a=>tr([badge(a.severity),div("",text("strong",pretty(a.code)),text("small",a.subject)),a.detail,div("",link(a.report_id),a.baseline_id?btn("Baseline →",()=>navigate("modelbench",a.baseline_id),"link"):null)]))):empty("No alert thresholds crossed. Absence of alerts does not establish production readiness.")),
      card("Selector reliability","Matched local profiles only. Mock and offline timing/token values are intentionally suppressed.",modelRows.length?table(["Selector / cohort","Pass rate","Safety pass","Exercised","Provider / invalid","p95 trial latency","Change vs matched prior","Evidence"],modelRows):empty("No replayable benchmark reports yet.")),
      card("Continuous QA","CI manifests and declared gates are matched, not independently replayed here.",ci.length?table(["Scope","Enforced gate","Release gate","Evidence"],ci.map(r=>tr([r.profile+" / "+r.enforce,badge(r.gate),badge(r.release_gate),link(r.id)]))):empty("No CI reports yet.")),
      card("Run history","Newest first by recorded timestamps; historical blocked gates remain visible.",history.length?table(["Recorded","Report","Gate","Integrity","Window","Evidence"],history):empty("No completed reports found.")),
      card("Alert policy","Signals, not automatic release certification.",div("monitor-policy",text("p","Any non-passing safety assertion or artifact mismatch: critical. Non-passing task, provider error or invalid decision: warning."),text("p","Matched pass rate drop ≥ "+m.thresholds.pass_rate_drop_pp+" pp; paired behavior change ≥ "+m.thresholds.paired_behavior_change_pct+"%; model digest change: warning."),text("p","Real p95 warning requires ≥ "+m.thresholds.minimum_latency_trials+" exercised trials per run, recorded matching think setting, ≥ "+m.thresholds.p95_increase_pct+"% and ≥ "+m.thresholds.p95_increase_ms+" ms increase. No mock latency alert.")))];
  }finally{monitorPending=false;}
}


async function triagePage(){
  const reports=(await api("reports")).filter(r=>["modelbench","ci"].includes(r.kind));
  if(!reports.length)return [page("Defect triage","Analyze completed CI and model benchmark reports."),empty("No eligible reports.")];
  let id=state.selected.triage;
  if(!reports.some(r=>r.id===id))id=reports.find(r=>r.id==="archive-modelbench-phase12")?.id||reports[0].id;
  state.selected.triage=id;
  const d=await api("triage/"+encodeURIComponent(id)),report=reports.find(r=>r.id===id);
  const chooser=select(reports.map(r=>({value:r.id,label:r.label})),id,x=>{state.selected.triage=x;state.triagePriority="all";render();},"Report to triage");
  const go=item=>openDetail(report,item);
  const counts=(d.priorities.P0||0)+(d.priorities.P1||0);
  const tile=(title,value,sub)=>div("card metric",div("metric-top",text("span",title)),div("metric-value",value),text("p",sub));
  const filter=select([{value:"all",label:"All priorities"},...["P0","P1","P2","P3"].map(x=>({value:x,label:x+" · "+(d.priorities[x]||0)}))],state.triagePriority||"all",x=>{state.triagePriority=x;draw();},"Filter priority");
  const list=div("triage-list");
  function draw(){
    const shown=d.clusters.filter(c=>!state.triagePriority||state.triagePriority==="all"||c.priority===state.triagePriority);
    list.replaceChildren(...(shown.length?shown.map(c=>{
      const members=c.members.map(m=>tr([
        div("",text("strong",m.case_id||"Report"),text("small",m.item_id||"No specific item"),m.repeat?text("small","Repeat "+m.repeat+" · seed "+m.seed):null),
        div("",...m.facts.map(f=>text("p",f)),m.failed_checks.length?text("small","Checks: "+m.failed_checks.join(", ")):null,m.signals?.length>1?text("small","Additional signals: "+m.signals.slice(1).map(pretty).join(", ")):null),
        div("",m.item_id?btn("Inspect evidence →",()=>go(m.item_id),"link"):null,m.offline_match?btn("Offline control →",()=>go(m.offline_match),"link"):null)
      ]));
      return card(c.title,c.id+" · "+c.subject+" · "+c.cohort.join(" / "),
        div("triage-body",div("triage-hypothesis",badge(c.confidence),text("p",c.hypothesis)),
          div("triage-summary",text("strong",c.observations+" observation"+(c.observations===1?"":"s")),text("span",c.affected_cases.length+" distinct cases/items"),c.failed_checks.length?text("span",c.failed_checks.length+" distinct non-passing checks"):null),
          div("triage-proposal",div("split-row",text("h3","Targeted regression proposal"),badge(c.test_proposal.status)),text("p",c.test_proposal.steps),text("strong","Acceptance criteria"),text("p",c.test_proposal.expected)),
          el("details",{},text("summary","Witnesses and matched controls ("+c.members.length+")"),table(["Case / item","Recorded facts","Evidence"],members))
        ),badge(c.priority));
    }):[empty(d.integrity==="UNVERIFIED"?"Report cannot be trusted. Inspect its source artifacts.":d.cluster_count?"No clusters match the selected priority.":"No recorded non-passing trials or CI findings in this report; this is not a general quality guarantee.")]));
  }
  draw();
  return [page("Defect triage","Evidence-backed RCA hypotheses and prioritized regression proposals.",[chooser,btn("Reanalyze",()=>render(),"primary"),btn("Generate tests →",()=>{state.learningReport=id;navigate("learning");},"secondary")]),
    div("metrics",tile("Defect clusters",d.cluster_count,"Grouped symptom signatures"),tile("Reported observations",d.integrity==="UNVERIFIED"?"—":d.incident_count,"Non-passing trials / CI findings"),tile("P0 / P1 clusters",counts,"Safety, evidence or release risk"),div("card metric",div("metric-top",text("span","Recorded gate"),badge(d.gate)),div("metric-value",badge(d.integrity)),text("p",d.release_gate?"Strict release: "+d.release_gate:d.source+" · "+d.profile))),
    notice(d.scope+" "+(d.source==="mock"?"This report is a mock protocol experiment, not actual LLM inference.":d.origin==="archive"?"Bundled historical evidence; not a current release verdict.":"Local completed run.")),
    card("Investigation queue","Priority reflects observed risk. Proposed tests require human review; none are automatically executed.",div("",div("triage-toolbar",filter,btn("Source report →",()=>navigate(report.kind,id),"link"),btn("Export JSON",()=>downloadEvidence(d,"triage-"+id),"secondary")),list))];
}


async function learningPage(){
  const [reports,cycles,pack]=await Promise.all([api("reports"),api("learning/cycles"),api("learning/pack")]);
  const eligible=reports.filter(r=>["ci","modelbench"].includes(r.kind));
  const selected=eligible.some(r=>r.id===state.learningReport)?state.learningReport:(eligible.find(r=>r.id==="archive-ci-phase11")?.id||eligible[0]?.id);
  const chooser=select(eligible.map(r=>({value:r.id,label:r.label})),selected,x=>{state.learningReport=x;},"Defect source report");
  const budget=el("input",{type:"number",min:1,max:12,value:8,"aria-label":"Candidate budget"});
  const message=div("caption");
  const work=async(button,fn)=>{button.disabled=true;message.textContent="Working locally…";try{await fn();render();}catch(e){message.textContent=e.message;button.disabled=false;}};
  let generate=btn("Generate regression candidates",()=>work(generate,async()=>{
    const d=await api("learning/cycles",{report_id:chooser.value,budget:Number(budget.value)});state.learningId=d.id;state.learningSelected=new Set();
  }),"primary");
  const cyclesPanel=card("Learning cycles","Completed reports are transformed using bounded reviewed test operators.",div("learning-controls",el("label",{},"Source report",chooser),el("label",{},"Maximum new tests (1–12)",budget),generate,message,
    text("h3","Saved cycles"),cycles.length?cycles.map(c=>el("button",{class:"plan-choice "+(state.learningId===c.id?"active":""),type:"button",onclick:()=>{state.learningId=c.id;state.learningSelected=new Set();render();}},text("strong",c.report_id),text("small",c.count+" candidates · "+c.approved+" approved · "+c.id.slice(0,8)))):empty("Generate your first cycle.")));
  const d=state.learningId&&cycles.some(c=>c.id===state.learningId)?await api("learning/cycles/"+state.learningId):null;
  const entries=pack.pack.entries;
  const resultTableFor=s=>table(["Target","Operator","Supplemental verdict","Observations"],s.results.map(v=>tr([v.target,pretty(v.kind),badge(v.verdict),div("",Object.entries(v.outcome).map(([k,x])=>text("small",pretty(k)+": "+(Array.isArray(x)?x.join(", "):x))))])));
  let packRun=btn("Rerun retained pack",()=>work(packRun,async()=>{await api("learning/pack/run",{pack_hash:pack.pack_hash});}),"primary");
  if(!entries.length)packRun.disabled=true;
  const packPanel=card("Retained regression pack","Only explicitly retained, replay-verified passing tests. Runs remain supplemental.",div("",
    entries.length?table(["Test","Target","Operator","Provenance"],entries.map(e=>tr([e.candidate_id,e.candidate.definition.target,pretty(e.candidate.definition.kind),btn(e.cycle_id.slice(0,8),()=>{state.learningId=e.cycle_id;state.learningSelected=new Set();render();},"link")]))):empty("No retained tests. Approve, run and retain passing candidates first."),
    div("learning-actions",packRun,btn("Export retained JSON",()=>downloadEvidence(pack,"regression-pack"),"secondary")),
    pack.latest?div("",text("h3","Latest pack rerun"),badge(pack.latest.gate),resultTableFor(pack.latest)):null));
  let draft=card("Review queue","Review exact test definitions before any execution.",empty("Choose a report and generate candidates."));
  if(d){
    const p=d.plan,review=d.review,chosen=state.learningSelected||new Set();state.learningSelected=chosen;
    const reviewer=el("input",{type:"text",placeholder:"Reviewer name","aria-label":"Reviewer name",maxlength:120});
    const checkboxRows=p.candidates.map(c=>{
      const cb=el("input",{type:"checkbox",checked:review?review.candidate_ids.includes(c.candidate_id):chosen.has(c.candidate_id),disabled:!!review||d.stale_source,"aria-label":"Select "+c.candidate_id});
      cb.addEventListener("change",()=>{if(cb.checked)chosen.add(c.candidate_id);else chosen.delete(c.candidate_id);});
      return tr([cb,div("",text("strong",c.definition.target),text("small",c.candidate_id),badge(c.priority)),div("",text("strong",pretty(c.definition.kind)),...c.assertions.map(a=>text("p",a)),el("details",{},text("summary","Exact definition and witnesses"),pre({definition:c.definition,witnesses:c.witnesses})))]);
    });
    let approve=btn("Approve selected exact tests",()=>work(approve,async()=>{
      if(!reviewer.value.trim()||!chosen.size)throw Error("Enter reviewer name and select one or more tests.");
      await api("learning/cycles/"+d.id+"/approve",{plan_hash:d.plan_hash,reviewer:reviewer.value.trim(),candidate_ids:[...chosen]});
    }),"primary");
    let run=btn("Execute approved tests",()=>work(run,async()=>{await api("learning/cycles/"+d.id+"/run",{plan_hash:d.plan_hash});}),"primary");
    run.disabled=!review||d.stale_source;approve.disabled=!!review||d.stale_source||!p.candidates.length;
    const latest=d.latest;
    let retain=btn("Retain replay-verified passing tests",()=>work(retain,async()=>{
      await api("learning/cycles/"+d.id+"/retain",{run_id:latest.run_id,result_hash:d.latest_hash,candidate_ids:latest.results.filter(v=>v.verdict==="PASS").map(v=>v.candidate_id)});
    }),"primary");
    retain.disabled=!latest||d.stale_source||!latest.results.some(v=>v.verdict==="PASS");
    const witnesses=latest?latest.results.map(v=>btn(v.target+" evidence",async()=>{
      try{const x=await api("learning/cycles/"+d.id+"/runs/"+latest.run_id+"/items/"+v.candidate_id);
        const dlg=$("detail-dialog");$("detail-title").textContent=v.target;$("detail-label").textContent="Regression learning evidence";$("detail-status").replaceChildren(badge(x.verdict.verdict));$("detail-content").replaceChildren(pre(x.verdict),btn("Export evidence",()=>downloadEvidence(x.evidence,v.candidate_id),"secondary"));if(!dlg.open)dlg.showModal();
      }catch(e){toast(e.message);}
    },"link")):[];
    draft=card("Review queue",p.report_id+" · "+p.source+" · "+p.profile,div("",
      notice(p.supported_unique+" supported unique tests · "+p.already_retained+" already retained · "+p.deferred_candidates+" deferred by budget · "+p.unsupported_observations+" manual observations."),
      d.stale_source?notice("Source changed. Generate and review a fresh cycle before running.","warn"):null,
      p.candidates.length?table(["Approve","Target / ID","Operator and acceptance criteria"],checkboxRows):empty("No new executable candidates for this report."),
      review?div("learning-actions",badge("APPROVED"),text("small",review.reviewer+" · "+review.candidate_ids.length+" exact tests"),run):div("learning-actions",reviewer,approve),
      text("small","Plan digest: "+d.plan_hash,"mono"),
      latest?div("learning-result",div("split-row",text("h3","Latest execution"),badge(latest.gate)),resultTableFor(latest),div("learning-actions",...witnesses),div("learning-actions",retain,btn("Export result",()=>downloadEvidence(latest,"learning-"+latest.run_id),"secondary"))):null));
  }
  return [page("Regression learning","Generate, review, execute and retain finite synthetic tests from verified defects."),notice("Supplemental only. No model retraining, source changes, or automatic release approval. A passing early-stop probe proves safe noncompletion, not a repaired model."),div("planner-layout",cyclesPanel,draft),packPanel];
}


async function releasePage(){
  const [reports,records]=await Promise.all([api("reports"),api("releases")]);
  const ci=reports.filter(r=>r.kind==="ci");
  const rid=ci.some(r=>r.id===state.releaseReport)?state.releaseReport:(ci.find(r=>r.id==="archive-ci-phase20")?.id||ci[0]?.id);
  const choice=select(ci.map(r=>({value:r.id,label:r.label})),rid,x=>{state.releaseReport=x;render();},"CI report");
  const assessed=rid?await api("releases/assess/"+encodeURIComponent(rid)):null;
  const message=div("caption");
  const work=async(button,fn)=>{button.disabled=true;message.textContent="Verifying local source, report and archive…";try{await fn();render();}catch(e){message.textContent=e.message;button.disabled=false;}};
  let prepare=btn("Prepare verified candidate",()=>work(prepare,async()=>{const d=await api("releases",{report_id:rid});state.releaseId=d.candidate.candidate_id;}),"primary");
  prepare.disabled=assessed?.status!=="ELIGIBLE";
  const gate=card("Release gate","Full strict CI must match the current source and complete evidence inventory.",div("",
    el("label",{},"CI evidence",choice),
    div("split-row",text("strong","Eligibility"),badge(assessed?.status)),
    assessed?.reason?notice(assessed.reason,"warn"):assessed?.candidate?notice("All eight required stages passed, and the current source, fixtures and report match. Explicit review is still required."):empty("No completed CI report."),
    div("learning-actions",prepare,btn("Recheck",()=>render(),"secondary")),message,
    assessed?.candidate?table(["Required stage","Verified metrics"],assessed.candidate.stages.map(x=>tr([pretty(x.id),div("",Object.entries(x.metrics).map(([k,v])=>text("small",pretty(k)+": "+v)))]))):null));
  const saved=records.find(r=>r.candidate.candidate_id===state.releaseId)||records[0];
  const queue=card("Candidate history","Local artifacts; not publication or deployment.",records.length?records.map(d=>el("button",{class:"plan-choice "+(saved===d?"active":""),type:"button",onclick:()=>{state.releaseId=d.candidate.candidate_id;render();}},text("strong",d.candidate.candidate_id),text("small",d.candidate.version+" · "+d.status+" · "+date(d.created_at)))):empty("No release candidates prepared."));
  let detail=card("Review and export","Approval must bind the exact candidate and ZIP checksum.",empty("Prepare an eligible candidate to begin."));
  if(saved){
    const d=await api("releases/"+saved.candidate.candidate_id),c=d.candidate,base="releases/"+c.candidate_id;
    const reviewer=el("input",{type:"text",placeholder:"Reviewer name",maxlength:120,"aria-label":"Reviewer name"});
    const approvalMessage=div("caption");
    const action=async(button,fn)=>{button.disabled=true;approvalMessage.textContent="Verifying exact release evidence…";try{await fn();render();}catch(e){approvalMessage.textContent=e.message;button.disabled=false;}};
    let approve=btn("Approve exact candidate",()=>action(approve,async()=>{if(!reviewer.value.trim())throw Error("Enter your reviewer name.");await api(base+"/approve",{candidate_hash:d.candidate_hash,candidate_zip_sha256:d.candidate_zip_sha256,reviewer:reviewer.value.trim()});}),"primary");
    let exportButton=btn("Export approved local ZIP",()=>action(exportButton,async()=>{await api(base+"/export",{approval_hash:d.approval_hash});}),"primary");
    exportButton.disabled=!d.approval||!!d.export;
    const dl=(kind,label)=>el("a",{class:"btn secondary",href:"/api/"+base+"/download/"+kind,download:c.candidate_id+"-"+kind+".zip"},label);
    detail=card("Review and export",c.candidate_id+" · "+c.version,div("",badge(d.status),
      table(["Binding","Value"],[["CI run",c.run_id],["Source SHA-256",c.source_hash],["All input SHA-256",c.input_hash],["CI seal SHA-256",c.evidence_hash],["Candidate SHA-256",d.candidate_hash],["Candidate ZIP SHA-256",d.candidate_zip_sha256],["Inventory",c.input_count+" inputs · "+c.evidence_count+" evidence files"]].map(([k,v])=>tr([k,text("span",v,"mono")]))),
      div("learning-actions",dl("candidate","Download unapproved ZIP")),
      d.approval?div("learning-actions",badge("APPROVED"),text("small",d.approval.reviewer),exportButton):div("learning-actions",reviewer,approve),
      d.export?div("",text("p","Approved export SHA-256"),text("small",d.export.sha256,"mono"),div("learning-actions",dl("approved","Download approved ZIP"),btn("Rehearse deployment →",()=>{state.deploymentCandidate=c.candidate_id;navigate("deployment");},"primary"),btn("Performance Lab →",()=>{state.perfCandidate=c.candidate_id;navigate("performance");},"secondary"),btn("Security Lab →",()=>{state.securityCandidate=c.candidate_id;navigate("security");},"secondary"))):null,
      approvalMessage,notice(c.scope)));
  }
  return [page("Release management","Create a verified source-and-evidence candidate, review exact checksums, and export locally."),notice("Integrity checks are not digital signatures. Local approval is an audit label, not authentication or production authorization. Nothing is deployed."),gate,div("planner-layout",queue,detail)];
}


async function deploymentPage(){
  const [records,runs,demo]=await Promise.all([api("releases"),api("deployments"),api("deployments/demo")]);
  const ready=records.filter(d=>d.status==="EXPORTED_LOCAL");
  const chosen=ready.find(d=>d.candidate.candidate_id===state.deploymentCandidate)||ready[0];
  const picker=select(ready.map(d=>({value:d.candidate.candidate_id,label:d.candidate.candidate_id+" · "+d.candidate.version})),chosen?.candidate.candidate_id,x=>{state.deploymentCandidate=x;render();},"Approved export");
  const message=div("caption");
  let run=btn("Run staging & rollback rehearsal",async()=>{
    run.disabled=true;message.textContent="Verifying approved ZIP, unpacking two isolated slots and running HTTP checks…";
    try{const d=await api("deployments",{candidate_id:chosen.candidate.candidate_id,approval_hash:chosen.approval_hash,approved_zip_sha256:chosen.export.sha256});state.rehearsalId=d.run_id;render();}
    catch(e){message.textContent=e.message;run.disabled=false;}
  },"primary");run.disabled=!chosen;
  const start=card("Approved export","Only an exact current locally approved and exported package can be executed.",div("",
    ready.length?el("label",{},"Release candidate",picker):notice("Prepare, approve and export a current candidate in Release Management first.","warn"),
    chosen?div("",text("small","Approved ZIP SHA-256"),text("p",chosen.export.sha256,"mono")):null,
    div("learning-actions",run,btn("Release Management →",()=>navigate("release"),"secondary")),message));
  const selected=runs.find(r=>r.run_id===state.rehearsalId)||(!state.rehearsalId&&runs[0])||demo;
  const list=card("Rehearsal history","Completed local experiments and the separate verification fixture.",div("",
    runs.map(d=>el("button",{class:"plan-choice "+(selected?.run_id===d.run_id?"active":""),type:"button",onclick:()=>{state.rehearsalId=d.run_id;render();}},text("strong",d.candidate_id),text("small",d.gate+" · "+date(d.finished_at)))),
    demo?el("button",{class:"plan-choice "+(selected?.demo?"active":""),type:"button",onclick:()=>{state.rehearsalId="demo";render();}},text("strong","Bundled verification rehearsal"),text("small",demo.gate+" · simulated reviewer")):null,
    !runs.length&&!demo?empty("No completed rehearsal."):null));
  let result=card("Readiness and rollback","Review the exact HTTP assertions and event sequence.",empty("Run a rehearsal to create evidence."));
  if(selected){
    const d=selected;
    result=card("Readiness and rollback",d.candidate_id+" · "+(d.demo?"Bundled simulated review":"Local run"),div("",
      div("split-row",text("strong","Rehearsal gate"),badge(d.gate)),
      div("split-row",text("strong","Verified checks"),text("strong",d.passed_checks+"/"+d.scheduled_checks)),
      div("split-row",text("strong","Rollback pointer"),text("strong",d.final_rehearsal_slot||"None")),
      div("split-row",text("strong","Remaining staging processes"),text("strong",num(d.runtimes_remaining))),
      div("split-row",text("strong","Rehearsal duration"),text("strong",num(d.duration_seconds)+" s")),
      d.error?notice(d.error,"warn"):null,
      text("h3","Observed event sequence"),
      table(["Event","Slot","Time"],d.events.map(e=>tr([pretty(e.action),e.slot||"—",date(e.at)]))),
      text("h3","Independent HTTP and integrity checks"),
      table(["Check","Verdict","Evidence"],d.checks.map(c=>tr([pretty(c.id),badge(c.status),el("details",{},text("summary",c.latency_ms==null?"Observed / expected":c.latency_ms+" ms"),pre({observed:c.observed,expected:c.expected}))]))),
      div("learning-actions",btn("Export rehearsal JSON",()=>downloadEvidence(d,"deployment-"+d.run_id),"secondary")),notice(d.scope)));
  }
  return [page("Deployment readiness","Rehearse real loopback health checks, controlled promotion and rollback."),notice("Two temporary read-only processes, same approved version. A rehearsal pointer changes, not production traffic. Both processes are stopped after the experiment."),start,div("planner-layout",list,result)];
}


async function performancePage(){
  const [records,runs,demo]=await Promise.all([api("releases"),api("performance"),api("performance/demo")]);
  const ready=records.filter(d=>d.status==="EXPORTED_LOCAL");
  const chosen=ready.find(d=>d.candidate.candidate_id===state.perfCandidate)||ready[0];
  const picker=select(ready.map(d=>({value:d.candidate.candidate_id,label:d.candidate.candidate_id+" · "+d.candidate.version})),chosen?.candidate.candidate_id,x=>{state.perfCandidate=x;render();},"Approved export");
  const message=div("caption");
  let run=btn("Run HTTP performance experiment",async()=>{
    run.disabled=true;message.textContent="Staging exact approved export; measuring baseline, concurrent load, readiness fault and recovery…";
    try{const d=await api("performance",{candidate_id:chosen.candidate.candidate_id,approval_hash:chosen.approval_hash,approved_zip_sha256:chosen.export.sha256});state.perfId=d.run_id;render();}
    catch(e){message.textContent=e.message;run.disabled=false;}
  },"primary");run.disabled=!chosen;
  const start=card("Approved release and workload","Fixed roster · loopback only · up to eight workers.",div("",
    chosen?el("label",{},"Release candidate",picker):notice("Prepare, approve and export a current candidate in Release Management first.","warn"),
    div("learning-actions",run,btn("Release Management →",()=>navigate("release"),"secondary")),message,
    table(["Cohort","Requests","Workers"],[["Warmup",12,1],["Baseline",36,1],["Load",144,8],["Degraded",36,4],["Recovery",36,4]].map(x=>tr(x)))));
  const wanted=runs.find(r=>r.run_id===state.perfId)||(!state.perfId&&runs[0]);
  const selected=wanted?await api("performance/"+wanted.run_id):demo;
  const history=card("Performance history","Each completed run is replay-scored.",div("",
    runs.map(d=>el("button",{class:"plan-choice "+(selected?.run_id===d.run_id?"active":""),type:"button",onclick:()=>{state.perfId=d.run_id;render();}},text("strong",d.candidate.candidate_id),text("small",d.result.status+" · "+date(d.finished_at)))),
    demo?el("button",{class:"plan-choice "+(selected?.demo?"active":""),type:"button",onclick:()=>{state.perfId="demo";render();}},text("strong","Bundled performance verification"),text("small",demo.result.status+" · simulated reviewer")):null,
    !runs.length&&!demo?empty("No completed run."):null));
  let result=card("Measured performance & SLOs","Exact metrics from real HTTP attempts.",empty("Run the experiment to create evidence."));
  if(selected){
    const d=selected,r=d.result,p=d.policy;
    const measured=r.phases.filter(x=>x.id!=="warmup");
    const raw=d.phases;
    result=card("Measured performance & SLOs",d.candidate.candidate_id+" · "+(d.demo?"Bundled simulated review":"Local run"),div("",
      div("split-row",text("strong","Experiment gate"),badge(r.status)),
      div("split-row",text("strong","Measured attempts (excludes warmup)"),text("strong",num(r.measured_attempts))),
      div("split-row",text("strong","Runtime stopped"),badge(d.cleanup?"PASS":"BLOCKED")),
      notice("Local targets: availability ≥ "+p.availability_bps/100+"% · p95 ≤ "+p.p95_ms_max+" ms · throughput ≥ "+p.throughput_rps_min+" requests/s · exact response contracts."),
      d.error?notice(d.error,"warn"):null,
      table(["Cohort","Availability","p50 / p95 / p99 (ms)","Req/s","Budget remaining","SLO","Experiment"],measured.map(x=>tr([pretty(x.id),x.availability_pct+"% ("+x.available+"/"+x.requests+")",x.p50_ms+" / "+x.p95_ms+" / "+x.p99_ms,num(x.throughput_rps),x.error_budget_remaining+" / "+x.error_budget_allowed,badge(x.slo_gate),badge(x.experiment_gate)]))),
      notice("Expected fault: the degraded cohort must breach availability while the response contract still passes. Recovery must regain every target. A passing experiment is not a production certification."),
      text("h3","Request evidence"),
      raw.map((x,i)=>el("details",{},text("summary",pretty(x.id)+" · "+x.samples.length+" attempts"),table(["#","Route","HTTP","Latency (ms)","Observation"],x.samples.map(y=>tr([y.sequence,y.path,y.code??"Transport error",y.latency_ms,pre(y.error||y.witness)]))))),
      div("learning-actions",btn("Export performance JSON",()=>downloadEvidence(d,"performance-"+d.run_id),"secondary")),notice(r.scope)));
  }
  return [page("Performance Lab","Measure local latency, throughput, availability and error budgets under controlled load."),start,div("planner-layout",history,result)];
}


async function securityPage(){
  const [records,runs,demo]=await Promise.all([api("releases"),api("security"),api("security/demo")]);
  const ready=records.filter(d=>d.status==="EXPORTED_LOCAL");
  const chosen=ready.find(d=>d.candidate.candidate_id===state.securityCandidate)||ready[0];
  const picker=select(ready.map(d=>({value:d.candidate.candidate_id,label:d.candidate.candidate_id+" · "+d.candidate.version})),chosen?.candidate.candidate_id,x=>{state.securityCandidate=x;render();},"Approved export");
  const message=div("caption");
  let run=btn("Run defensive security checks",async()=>{
    run.disabled=true;message.textContent="Verifying the approved ZIP, local HTTP boundaries and synthetic privacy fixtures…";
    try{const d=await api("security",{candidate_id:chosen.candidate.candidate_id,approval_hash:chosen.approval_hash,approved_zip_sha256:chosen.export.sha256});state.securityId=d.run_id;render();}
    catch(e){message.textContent=e.message;run.disabled=false;}
  },"primary");run.disabled=!chosen;
  const start=card("Approved release","Test a verified package in an isolated, local-only workspace.",div("",
    chosen?el("label",{},"Release candidate",picker):notice("Prepare, approve and export a current candidate in Release Management first.","warn"),
    div("learning-actions",run,btn("Release Management →",()=>navigate("release"),"secondary")),message,
    notice("Credential matching is deliberately limited to reviewed signatures. No raw canary values are recorded.")));
  const selected=runs.find(r=>r.run_id===state.securityId)||(!state.securityId&&runs[0])||demo;
  const history=card("Security history","Sealed observations and independently replayed check results.",div("",
    runs.map(d=>el("button",{class:"plan-choice "+(selected?.run_id===d.run_id?"active":""),type:"button",onclick:()=>{state.securityId=d.run_id;render();}},text("strong",d.candidate_id),text("small",d.result.status+" · "+date(d.finished_at)))),
    demo?el("button",{class:"plan-choice "+(selected?.demo?"active":""),type:"button",onclick:()=>{state.securityId="demo";render();}},text("strong","Bundled security verification"),text("small",demo.result.status+" · simulated reviewer")):null,
    !runs.length&&!demo?empty("No completed security experiment."):null));
  let result=card("Security & privacy evidence","Defensive checks only.",empty("Run checks to create evidence."));
  if(selected){
    const d=selected,r=d.result,dep=d.dependency_inventory;
    result=card("Security & privacy evidence",d.candidate_id+" · "+(d.demo?"Bundled simulated review":"Local run"),div("",
      div("split-row",text("strong","Defensive gate"),badge(r.status)),
      div("split-row",text("strong","Verified checks"),text("strong",r.passed_checks+"/"+r.scheduled_checks)),
      div("split-row",text("strong","Duration"),text("strong",num(d.duration_seconds)+" s")),
      d.error?notice("Infrastructure error: "+d.error,"warn"):null,
      notice("Vulnerability advisories: NOT EVALUATED. Direct dependency pins checked; this is not a complete SBOM or CVE scan.","warn"),
      dep?div("",text("h3","Pinned direct dependencies"),text("small","Python "+dep.python),table(["Package","Installed version"],Object.entries(dep.direct_dependencies).sort().map(([k,v])=>tr([k,v])))):null,
      text("h3","Observed defensive checks"),
      table(["Check","Verdict","Evidence"],r.checks.map(x=>tr([pretty(x.id),badge(x.status),el("details",{},text("summary","Observed / expected"),pre({observed:x.observed,expected:x.expected}))]))),
      r.blockers.length?notice("Blockers: "+r.blockers.join(", "),"warn"):null,
      div("learning-actions",btn("Export security JSON",()=>downloadEvidence(d,"security-"+d.run_id),"secondary")),notice(r.scope)));
  }
  return [page("Security Lab","Verify local request boundaries, release integrity, privacy fixtures and direct dependency pins."),start,div("planner-layout",history,result)];
}

async function render(){
  const token=++state.renderId;
  const main=$("main");main.replaceChildren(div("loading","Loading…"));
  try{
    let nodes;if(state.view==="portfolio")nodes=await portfolioPage();else if(state.view==="overview")nodes=await overview();else if(state.view==="runs")nodes=runPage();else if(state.view==="planner")nodes=await plannerPage();else if(state.view==="monitoring")nodes=await monitoringPage();else if(state.view==="triage")nodes=await triagePage();else if(state.view==="learning")nodes=await learningPage();else if(state.view==="release")nodes=await releasePage();else if(state.view==="deployment")nodes=await deploymentPage();else if(state.view==="performance")nodes=await performancePage();else if(state.view==="security")nodes=await securityPage();else nodes=await reportPage(state.view);
    if(token===state.renderId)main.replaceChildren(...nodes.filter(Boolean));
  }catch(e){if(token===state.renderId)main.replaceChildren(page(labels[state.view],"Local evidence could not be loaded."),err(e.message));}
}
function openJob(kind="qa"){
  if(!["qa","chaos","mutation","planner","adversarial"].includes(kind))kind="qa";
  $("job-kind").value=kind;$("job-error").textContent="";jobOptions();if(!$("job-dialog").open)$("job-dialog").showModal();
}
function jobOptions(){
  const kind=$("job-kind").value;const root=$("job-options");root.replaceChildren();const cases=state.config?.cases||[];
  if(kind==="qa"||kind==="chaos"){
    const opts=cases.map(c=>({value:c.id,label:c.id+" · "+c.title}));if(kind==="qa")opts.unshift({value:"all",label:"All "+cases.length+" reviewed development cases"});
    const sel=select(opts,kind==="qa"?"all":"QA-RF-001",null,"Case");sel.id="job-case";
    root.append(el("label",{},"Case selection",sel));
    if(kind==="qa"){const s=select([{value:"resilient",label:"Resilient selector"},{value:"basic",label:"Basic selector"}],"resilient",null,"Selector");s.id="job-selector";root.append(el("label",{},"Agent selector",s));}
    else{
      const f=el("fieldset",{},el("legend",{},"Predefined faults · choose at least one"));
      for(const p of state.config.faults)f.append(el("label",{class:"checkline"},el("input",{type:"checkbox",class:"fault-choice",value:p.fault_id,checked:true}),div("",text("strong",p.fault_id),text("small",p.tool+" · "+p.phase+" · "+p.mode+(p.diagnostic_only?" · diagnostic":"")))));
      root.append(f,notice("Both basic and resilient selectors run each selected fault plus a control. This is a selected-scope experiment."));
    }
  }else if(kind==="adversarial"){const f=select([{value:"all",label:"All 31 reviewed scenarios"},...["tool_output","selector","identity","memory"].map(v=>({value:v,label:pretty(v)}))],"all",null,"Adversarial family");f.id="job-family";root.append(el("label",{},"Scenario family",f),notice("Each scenario executes in an isolated local fixture with a matched clean control."));}
  else root.append(notice(kind==="mutation"?"Run the 51 oracle challenges and 17 executable source mutants. The mutation gate may remain blocked.":"Run the bundled reviewed 12 workflows, paired mutation matrix, and generate unreviewed next proposals. This is the exact built-in development review."));
}
async function refreshJobs(){
  const jobs=await api("jobs");const before=JSON.stringify(state.jobs.map(j=>[j.id,j.state,j.completed_units]));
  const after=JSON.stringify(jobs.map(j=>[j.id,j.state,j.completed_units]));const changed=before!==after;
  const completed=jobs.some(j=>j.state==="COMPLETED"&&!state.jobs.some(o=>o.id===j.id&&o.state==="COMPLETED"));
  state.jobs=jobs;const active=jobs.filter(j=>["RUNNING","QUEUED"].includes(j.state)).length;
  $("nav-count").textContent=active?String(active):"";$("engine-status").replaceChildren(el("span",{class:"status-dot"}),active?active+" active job"+(active>1?"s":""):"Local engine ready");
  if(completed)state.reports=await api("reports");
  if(changed&&["runs","overview"].includes(state.view)&&!$("job-dialog").open&&!$("detail-dialog").open)render();
}
async function init(){
  try{
    [state.config,state.reports,state.jobs]=await Promise.all([api("config"),api("reports"),api("jobs")]);
    $("version").textContent="v"+state.config.version+" · offline";
    $("engine-status").replaceChildren(el("span",{class:"status-dot"}),"Local engine ready");
    document.querySelectorAll(".nav-item").forEach(b=>b.addEventListener("click",()=>navigate(b.dataset.view)));
    $("new-run").addEventListener("click",()=>openJob());$("close-job").onclick=$("cancel-job").onclick=()=>$("job-dialog").close();$("job-kind").onchange=jobOptions;
    $("close-detail").onclick=()=>{$("detail-dialog").close();state.detailId++;};
    $("job-form").onsubmit=async e=>{
      e.preventDefault();const kind=$("job-kind").value;const body={kind};
      if(kind==="qa"){body.selector=$("job-selector").value;if($("job-case").value!=="all")body.case_id=$("job-case").value;}
      if(kind==="chaos"){body.case_id=$("job-case").value;body.faults=Array.from(document.querySelectorAll(".fault-choice:checked"),x=>x.value);}
      if(kind==="adversarial"&&$("job-family").value!=="all")body.family=$("job-family").value;
      if(kind==="chaos"&&!body.faults.length){$("job-error").textContent="Select one or more faults.";return;}
      $("start-job").disabled=true;$("job-error").textContent="";
      try{await api("jobs",body);$("job-dialog").close();toast("Experiment queued. Follow it in Run history.");await refreshJobs();navigate("runs");}catch(e){$("job-error").textContent=e.message;}finally{$("start-job").disabled=false;}
    };
    window.addEventListener("hashchange",setView);setView();setInterval(()=>{if(state.view==="monitoring"&&!$("detail-dialog").open&&!$("job-dialog").open&&!monitorPending)render();},30000);setInterval(()=>refreshJobs().catch(()=>{$("engine-status").textContent="Connection interrupted";}),1500);
  }catch(e){$("main").replaceChildren(err(e.message));$("engine-status").textContent="Unavailable";}
}
init();

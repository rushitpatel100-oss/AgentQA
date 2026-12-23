const fs=require("fs"), vm=require("vm"), assert=require("assert");
const fixture=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
class Node {
  constructor(tag="", value=""){this.tag=tag;this.children=[];this.value="";this.attrs={};this.listeners={};this.dataset={};this._text=value;this.className="";this.open=false;this.classList={toggle:()=>{},remove:()=>{},add:()=>{}};}
  append(...xs){for(let x of xs)this.children.push(x instanceof Node?x:new Node("#text",String(x)));}
  replaceChildren(...xs){this.children=[];this._text="";this.append(...xs);}
  setAttribute(k,v){this.attrs[k]=String(v);if(k.startsWith("data-"))this.dataset[k.slice(5)]=v;}
  addEventListener(k,fn){this.listeners[k]=fn;}
  get textContent(){return this._text+this.children.map(x=>x.textContent).join(" ");}
  set textContent(v){this._text=String(v);this.children=[];}
  querySelectorAll(tag){const found=[];function scan(n){for(const x of n.children){if(x.tag===tag)found.push(x);scan(x);}}scan(this);return found;}
  showModal(){this.open=true;} close(){this.open=false;}
}
const ids=new Map();
const document={getElementById:id=>{if(!ids.has(id))ids.set(id,new Node("div"));return ids.get(id);},createElement:t=>new Node(t),createTextNode:t=>new Node("#text",String(t)),querySelectorAll:()=>[]};
const context={Node,document,console,fetch:async path=>({ok:Object.hasOwn(fixture,path),json:async()=>Object.hasOwn(fixture,path)?fixture[path]:{detail:"Missing fixture "+path}}),location:{hash:"#overview"},setTimeout:()=>0,clearTimeout:()=>{}};
vm.createContext(context);
const src=fs.readFileSync("agentqa/dashboard/static/app.js","utf8").replace(/\ninit\(\);\s*$/, "\n");
vm.runInContext(src+ `
globalThis.validate = async function () {
  state.config=await api("config");state.reports=await api("reports");state.jobs=[];
  const str=nodes=>nodes.filter(Boolean).map(n=>n.textContent).join(" ");
  const portfolioText=str(await portfolioPage());
  if(!portfolioText.includes("Integrated assurance")||!portfolioText.includes("Integrated release evidence"))throw Error("Assurance view missing");
  const portfolio=await api("portfolio");
  if(portfolio.demo&&(!portfolioText.includes(portfolio.demo.candidate.candidate_id)||!portfolioText.includes(portfolio.integration_status)))throw Error("Integrated evidence missing");
  const monitorText=str(await monitoringPage());
  if(!monitorText.includes("Active alerts")||!monitorText.includes("Run history")||!monitorText.includes("mock-variable:latest"))throw Error("Monitoring values missing");
  for(const [id,expected] of [["archive-modelbench-phase12","Premature completion signal"],["archive-ci-phase11","Durable receipt reconciliation gap"],["archive-ci-phase13","No recorded non-passing"]]){
    state.selected.triage=id;state.triagePriority="all";const view=str(await triagePage());
    if(!view.includes(expected)||!view.includes("Investigation queue"))throw Error("Triage data missing: "+id);
  }
  const cycles=await api("learning/cycles");
  for(const c of cycles){
    state.learningId=c.id;state.learningSelected=new Set();
    const view=str(await learningPage());
    if(!view.includes("Retained regression pack")||!view.includes(c.approved?"Latest execution":"Approve selected exact tests"))throw Error("Learning view missing data");
  }
  state.releaseReport="archive-ci-phase15";
  const releaseText=str(await releasePage());
  if(!releaseText.includes("Release gate")||!releaseText.includes("BLOCKED")||!releaseText.includes("no Phase 16 integrity seal"))throw Error("Historical release eligibility not blocked");
  if(state.reports.some(r=>r.id==="archive-ci-phase20")){state.releaseReport="archive-ci-phase20";const checked=await api("releases/assess/archive-ci-phase20");if(!str(await releasePage()).includes(checked.status))throw Error("Release eligibility does not match the verified backend assessment");}
  const deploymentText=str(await deploymentPage());
  if(!deploymentText.includes("Approved export")||!deploymentText.includes("Readiness and rollback"))throw Error("Deployment page missing");
  const demo=await api("deployments/demo");if(demo&&(!deploymentText.includes("Bundled verification rehearsal")||!deploymentText.includes("Green Fault Detected")))throw Error("Deployment demo missing");
  const perfText=str(await performancePage());
  if(!perfText.includes("Performance testing")||!perfText.includes("Measured performance & SLOs"))throw Error("Performance view missing");
  const perfDemo=await api("performance/demo");if(perfDemo&&(!perfText.includes("Bundled performance verification")||!perfText.includes("Budget remaining")||!perfText.includes("Degraded")))throw Error("Performance demo missing");
  const securityText=str(await securityPage());
  if(!securityText.includes("Security testing")||!securityText.includes("Security & privacy evidence"))throw Error("Security view missing");
  const securityDemo=await api("security/demo");if(securityDemo&&(!securityText.includes("Bundled security verification")||!securityText.includes("NOT EVALUATED")||!securityText.includes("Staging Cleanup")))throw Error("Security demo missing");
  const overviewText=str(await overview());
  if(!overviewText.includes("Quality overview")||!overviewText.includes("Validation baseline")||!overviewText.includes("17/17")||!overviewText.includes("15/15")||!overviewText.includes("11/11")||!overviewText.includes(portfolio.assessment.status)||!overviewText.includes("Historical"))throw Error("Overview values or provenance missing");
  for(const [view,id] of [["qa","archive-qa"],["chaos","archive-chaos"],["mutation","archive-expanded"],["mutation","archive-mutation"],["workflows","archive-planner"],...state.reports.filter(r=>["ci","adversarial","modelbench"].includes(r.kind)).map(r=>[r.kind,r.id])]){
    state.selected[view]=id;
    const out=str(await reportPage(view));
    if(!out.includes("Test results")||!out.includes("Inspect"))throw Error("Report view missing");
    const report=await api("reports/"+id);const d=await api("reports/"+id+"/items/"+encodeURIComponent(report.items[0].id));
    await openDetail(report,report.items[0].id);
    const text=$("detail-content").textContent;
    if(text.includes("Loading evidence")||text.includes("Missing fixture"))throw Error("Detail failed: "+text);
    if(d.envelope){const p=d.envelope.payload;traceContent(p);assertions(d.verdict);stateContent(d.state_delta);}
    $("detail-dialog").close();
  }
  if(!str(await plannerPage()).includes("Generate proposals"))throw Error("Planner empty");
  state.plan=await api("plans/test-draft");if(!str(await plannerPage()).includes("Approve selected"))throw Error("Planner draft");
  state.plan=await api("plans/test-reviewed");if(!str(await plannerPage()).includes("Execute approved"))throw Error("Planner reviewed");
  for(const kind of ["qa","chaos","mutation","planner","adversarial"]){$("job-kind").value=kind;jobOptions();if(!$("job-options").textContent.length)throw Error("Job options "+kind);}
  return "PASS: data-backed render-function contract (not a browser/layout test), report views, details, review states and new-run options";
};`,context);
context.validate().then(console.log).catch(e=>{console.error(e);process.exitCode=1});

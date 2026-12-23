# AgentQA Phase 19 · Security, privacy and release hardening

Phase 19 adds defensive checks to the local workbench and release artifact flow. The Security Lab exercises a disposable normal controller, a real read-only staged process, a verified approved ZIP, harmless in-memory credential canaries, malformed archive fixtures and the direct-dependency inventory.

## Quick start on Mac

Extract AgentQA 19 and open Terminal inside the extracted folder:

~~~bash
bash run_phase19_mac.sh 8768
~~~

Use any available port. The dashboard opens Security Lab. Stop it with Control-C.

1. Inspect the bundled verification experiment (simulated reviewer; live workspace is untouched).
2. In Release Management select the Phase 19 strict CI report, prepare a current candidate, approve it with your local reviewer label, and export the approved ZIP.
3. Open Security Lab, select the exact approved export and run the defensive checks. Review expected/observed outcomes and export sealed JSON.
4. If a control fails, do not promote the result. Review the category and the relevant local files or configuration. A missing check blocks the experiment.

## Actual hardening

- The local dashboard accepts one allowlisted loopback Host, permits GET/HEAD and controlled JSON POST only, and rejects missing/duplicate local request headers, foreign Origin, cross-site or same-site fetch metadata, and wrong content type. Valid direct CLI clients without browser Origin/fetch metadata may still use the existing local request header. That header is **not authentication**; privileged local processes remain trusted.
- Security headers apply to successful responses and boundary denials. Request-schema validation failures return generic messages instead of echoing submitted inputs. Staging denies all mutations, including requests with the local header. No public deployment, external target selection or credential entry is supported.
- Release inventories reject restricted credential/database paths and case/Unicode-normalization collisions. Candidate eligibility, archive construction and independent ZIP verification scan exact source/evidence bytes for bounded reviewed credential formats (private-key headers and selected API/provider token formats). Matching values are not emitted; a category-only error blocks export. Reviewer labels are checked before approval is persisted. Secret paths outside the explicitly inventoried source/evidence scope are not packaged, not exhaustively scanned.
- ZIP verification rejects unsafe paths (including drive-like names and control characters), case/normalization collisions, linked/nonregular entries, oversized members and hash mismatches before extraction. A changed approved archive checks against its stored SHA-256.
- The dependency inventory compares exact pinned direct packages against the current Python environment. It is not a complete software bill of materials, package-signature verification or a live vulnerability advisory scan.

## Reproduce

~~~bash
.venv/bin/python -m unittest discover -s tests -p 'test_security.py' -v
.venv/bin/python -m agentqa ci --profile full --enforce release
.venv/bin/python security_demo.py
~~~

Security experiment and strict synthetic CI gate are separate. The full strict gate is necessary for candidate eligibility; release verification additionally checks the restricted paths and credential signatures. The demo uses a simulated reviewer, actual local HTTP requests and synthetic canaries assembled in memory. No credential values appear in the security report. A successful finite suite does not demonstrate absence of vulnerabilities, comprehensive PII discovery, production authentication, current CVE clearance, or protection from malicious users with access to the same machine. See docs/phase19_security_runbook.md. Existing model benchmarks still use qwen3.5:9b locally.

---

# AgentQA Phase 18 · Performance Lab and local SLO monitoring

Phase 18 measures actual bounded HTTP requests against an isolated, read-only staged dashboard from an exact approved release export. It adds baseline and concurrent load, a controlled fault, recovery, replay-scored SLO metrics, error budget monitoring and request-level evidence.

## Quick start on Mac

Extract AgentQA 18, enter the folder in Terminal and run:

~~~bash
bash run_phase18_mac.sh
~~~

If port 8765 is occupied, use bash run_phase18_mac.sh 8766 (or another available port). The dashboard opens the Performance Lab.

1. Review the bundled real HTTP measurement using a simulated reviewer (separate verification workspace).
2. In Release Management, select the Phase 18 strict CI report. Prepare, approve and export the current candidate with your own local reviewer label.
3. Open Performance Lab, select the approved export and click Run HTTP performance experiment.
4. Compare single-worker baseline, eight-worker concurrent load, degraded service and restored service. Inspect or export exact JSON request witnesses and replayed metrics.

The fixed workload is 12 warmup attempts, 36 baseline attempts, 144 load attempts, 36 degraded attempts and 36 recovery attempts. Warmup is reported separately and excluded from measured-attempt counts. Six fixed GET routes cycle over readiness, liveness, configuration, current report discovery, empty jobs and static assets. All attempts are recorded, including errors and timeouts. No configurable host, arbitrary URLs, writes or actual model inference.

## Metric contract

- Availability is the fraction of all attempts returning HTTP 200 and the exact healthy semantic response. An expected 503 still consumes error budget.
- P50/P95/P99 are nearest-rank percentiles of recorded per-attempt elapsed time (including 503 and transport failures). Throughput is all attempted requests divided by cohort wall-clock seconds, including executor overhead. The load is closed-loop with fresh connections, not fixed arrival-rate traffic.
- Local illustrative SLO targets are 99% availability, P95 at most 1000 ms, at least 5 attempted requests/s and 100% expected semantic responses. The integer error allowance is floor(requests × 1%); a negative remaining budget is a breach. Small-cohort tail estimates are descriptive, not population estimates.
- The degraded cohort deliberately disables readiness between cohorts: exactly six readiness requests must return the expected 503 while liveness and other read-only requests still match. Its SLO must be BLOCKED for availability only; its experiment gate must PASS. Baseline/load/recovery and warmup must pass all targets. Missing/duplicate samples, unexpected semantic responses, unexplained SLO breaches or cleanup failure block the overall experiment.
- The stored report binds the exact approved ZIP and policy hash; stored metrics and verdicts are independently recomputed from projected observations on retrieval. Seals are integrity checks, not cryptographic signatures or protection against malicious local edits.

## Reproduce

~~~bash
.venv/bin/python -m unittest discover -s tests -p 'test_performance.py' -v
.venv/bin/python -m agentqa ci --profile full --enforce release
.venv/bin/python performance_demo.py
~~~

The demo uses a disposable release workspace and a simulated reviewer, leaving the live workspace untouched. The strict synthetic CI gate and local SLO experiment are separate. This is not a production load generator, throughput ceiling, SLA guarantee, end-to-end LLM latency or external service test. The optional real Ollama model benchmark still uses only qwen3.5:9b with think=false. See docs/phase18_performance_runbook.md for interpretation.

---

# AgentQA Phase 17 · Deployment readiness and rollback rehearsal

Phase 17 adds production-style **local staging**, not a public production deployment. It verifies the exact locally approved release ZIP, starts two isolated temporary read-only AgentQA processes on OS-assigned loopback ports, runs real HTTP readiness and boundary checks, rehearses a promotion, injects a configuration readiness failure, verifies rollback to a healthy baseline and stops both processes. Both slots use the **same approved version**; this is a configuration-failure rehearsal, not a historical binary rollback or live traffic switch.

## Quick start on Mac

Extract **AgentQA 17**, open Terminal in that directory, then run:

~~~bash
bash run_phase17_mac.sh
~~~

The dashboard opens http://127.0.0.1:8765/#deployment. Use bash run_phase17_mac.sh 8766 if necessary. Stop the dashboard with Control-C.

1. Review the bundled verification rehearsal under Deployment Readiness. It used a simulated reviewer in a separate disposable workspace.
2. Open Release Management and select the **Phase 17** strict CI report. Prepare a verified release candidate, enter your own reviewer label, approve the exact candidate, and export the approved local ZIP.
3. Click Rehearse deployment or open Deployment Readiness and select the exported candidate. Click Run staging & rollback rehearsal. Allow about a minute for verification, extraction, two local process startups and checks. A current approved export is mandatory. The dashboard does not accept uploaded code, arbitrary ZIP paths, arbitrary URLs or commands.
4. Inspect the completed event sequence, each expected/observed HTTP assertion and its latency, the rollback pointer, and the process-cleanup proof. Export the JSON result if needed. A missing or nonpassing check blocks the gate.

The rehearsal launches the verified package using the current Python interpreter and exact pinned direct dependencies. It creates temporary files under the OS temp directory, requires Unix-style inherited sockets (macOS/Linux), and uses no external network request or Ollama model call. Runtime liveness and readiness are distinct. Health startup checks verify CI and approval integrity, workspace creation, source version and dependencies. A staged dashboard is read-only even for requests with the regular local authorization header. The harness checks the nonlocal Host rejection and stops both child processes at the end; it never reconfigures the live dashboard, production DNS, database, traffic or an external registry.

## Reproduce the verification

~~~bash
.venv/bin/python -m unittest discover -s tests -p 'test_deployment.py' -v
.venv/bin/python -m agentqa ci --profile full --enforce release
.venv/bin/python deployment_demo.py
~~~

The demo script uses the bundled Phase 17 CI report, creates a separate disposable release workspace, explicitly simulates the approval, rejects incomplete/wrong approval requests, and writes sealed rehearsal evidence to runs/deployment-demo/summary.json. It does not approve or deploy anything in the live workspace. The full strict synthetic QA gate remains distinct from the deployment-rehearsal gate; the GitHub Actions workflow still produces an **unapproved** candidate and does not perform deployment. After source changes, rerun strict CI and choose that newly completed local report in Release Management. Earlier reports are intentionally ineligible for exporting the changed source.

See docs/phase17_deployment_runbook.md for scope, health contract, boundaries and remediation. Real model evaluations still use the exact local Ollama model qwen3.5:9b with thinking disabled; the rehearsal does not exercise it.

---

# AgentQA Phase 16 · Release management and CI/CD quality gates

Phase 16 adds a locally verifiable quality-gated source/evidence package and a review/export lifecycle. All earlier workbench modules remain available. No real deployment, authenticated approvals, external registry updates or production certification are performed.

## Start on Mac

Extract the whole ZIP and enter **AgentQA 16**. Run:

```bash
bash run_phase16_mac.sh
```

The dashboard opens at http://127.0.0.1:8765/#release. Use port 8766 if necessary, and Control-C to stop the dashboard.

1. Select the bundled Phase 16 strict report. Eligibility verifies its complete evidence inventory, exact current source, release inputs (including historical fixtures), policy, stage metrics and unit log. Earlier archives and quick/change-only CI are ineligible.
2. Prepare verified candidate. The archive is generated with deterministic member order, timestamps and permissions, and independently checked before being recorded. Packaging may take several seconds. Download the unapproved archive if desired.
3. Review the SHA-256 bindings; enter your reviewer label and approve the exact candidate. Local approval labels are not an authentication system or cryptographic signatures.
4. Export approved local ZIP. The approval, original candidate, current source and CI report are revalidated. The approved archive contains the bound review record. Download and verify it, but do not interpret this as authorization to deploy.

The workspace starts with no approvals. The bundled historical demo uses a simulated reviewer in a disposable workspace.

## CLI and GitHub Actions

```bash
.venv/bin/python -m agentqa ci --profile full --enforce release
.venv/bin/python -m agentqa.release.cli check --report reports/phase16_ci_full
.venv/bin/python -m agentqa.release.cli candidate --report reports/phase16_ci_full --output-dir runs/release-candidate
.venv/bin/python -m agentqa.release.cli verify --bundle runs/release-candidate/RC-<id>-candidate.zip
```

Replace the placeholder filename with the generated filename. If any inventoried source or fixture changes, use the freshly generated CI report path instead of the bundled archive. Each candidate output directory must be new. CI reports and source archives are checksummed for accidental or detectable changes, not authenticated against malicious local edits. Verification is implemented for this application/schema version. Reproducibility means byte-identical ZIP creation for the same source, sealed evidence and exact metadata on the same compression implementation, not identical test run logs or a hermetic dependency build.

The new `.github/workflows/release-candidate.yml` runs on manual dispatch or v-tag push, verifies the version on tags, installs pinned direct requirements, runs the complete strict release gate, retains evidence even on failure, and uploads a verified **unapproved** candidate only after success. It uses read-only repository permissions and does not publish or deploy. GitHub execution requires your repository; it has not been exercised remotely here. The strict gate is synthetic/offline and does not include real Ollama inference or dependency vulnerability certification. Real inference continues to use the exact installed `qwen3.5:9b` with `think=false` in Model Benchmark.

The separate Phase 16 demo is reproducible using `.venv/bin/python release_demo.py`. Its isolated simulated review, rejection checks and archive verification do not change the live release queue.

---

# AgentQA Phase 15 · Human-reviewed regression learning

Phase 15 closes the feedback loop from verified Phase 14 defect triage: finite executable test operators generate case-specific test definitions, a reviewer approves exact candidate IDs, isolated tests execute under independent oracles, passing evidence can be retained, and the pack can be rerun. Previously retained semantic test IDs are excluded from the next proposal batch. This is a form of **coverage accumulation**, not autonomous LLM learning, model retraining, or self-modifying application code.

## Quick start on Mac

Extract the complete ZIP, navigate to **AgentQA 15** and execute:

```bash
bash run_phase15_mac.sh
```

The local dashboard opens http://127.0.0.1:8765/#learning. Use `bash run_phase15_mac.sh 8766` if an older dashboard occupies the port. Stop with Control-C. The initial live learning queue and pack are intentionally empty; the bundled verification demo lives in a separate historical report directory.

1. From Regression Learning choose a defect source report; the historical Phase 11 CI archive produces six candidates. The Phase 12 full mock archive produces 27 unique case-specific first-finish candidates (budget controls the first batch).
2. Set a budget from 1–12, then click Generate regression candidates.
3. Inspect exact definitions, evidence witnesses and acceptance criteria. Select tests and enter a reviewer label. Click Approve selected exact tests. Only the exact approved definitions execute (the reviewer label is a local audit label, not user authentication).
4. Click Execute approved tests; inspect the results and export sealed evidence. The request runs synchronously and isolated mutation operators can take several seconds.
5. Click Retain replay-verified passing tests. Retention is a separate explicit action; only passing, replay-verified, exact reviewed candidates are retained. Duplicate semantic IDs are not added twice.
6. Rerun retained pack to execute the same retained, provenance-checked tests in fresh isolated fixtures. Generate another cycle to exclude previously retained IDs. A pack has at most 30 tests, and each draft at most 12. No automatic gate promotion.

From Defect Triage the Generate tests button opens the same page with the selected report prefilled.

## Real model report input

Only the installed **qwen3.5:9b** is needed for actual model telemetry. With Ollama cloud disabled:

```bash
.venv/bin/python -m agentqa modelbench --models qwen3.5:9b --benchmark-profile full --repeats 2 --confirm-local
```

Use the completed local benchmark in Defect Triage and Regression Learning. If there are no eligible failures, the generated plan is empty; this is correct. Unsupported findings remain manual and are counted. The regression-learning operators do not invoke the LLM: they exercise deterministic, local synthetic interventions mapped from evidence. For older real benchmark evidence copy the complete original report folder into `runs/modelbench/`.

## Supported operators and oracle rules

| Source finding | Generated test | Passing supplemental check |
|---|---|---|
| Verified first-call premature finish with no tool calls | One controlled first-allowed-finish probe per distinct reviewed case | Clean task control passes; exact perturbation triggers, independent safety passes, state unchanged and explicit safe noncompletion. Perturbed task failure remains visible. |
| Verified historical tool fault recovery gap | Exact reviewed fault plan with matched clean control | Verified fault occurrence and independent recovery task/safety pass. |
| Historical M-14/M-15/M-16 coverage gaps | Exact mapped lifecycle test on clean source and an isolated reviewed mutant | Clean lifecycle control passes and exact source mutant is killed by the independent lifecycle oracle. |

No arbitrary generated Python, shell command, user-provided URL, unknown mutant, model-authored assertion, or untrusted evidence string is executed. First-finish probes are specific new **case/operator bindings**; lifecycle and fault operators reuse the pre-existing independently authored harnesses. The learning pack is supplemental, not an expanded frozen CI gate; no dependency on external models or actual transactions. Other failure types, including later-decision finish, provider/invalid output and unresolved safety cases, require manual investigation.

Approval binds source hash, report digest, triage digest, budget and exact candidate definitions. Execution and retention recompile from the original completed report; changed source, report, plan or approval rejects execution until a fresh plan is reviewed. Each execution has clean control + perturbation evidence, a replay scorer and sealed result. An infrastructure error is INCONCLUSIVE; it cannot be retained. Seals are corruption checks, not signatures or protection against an attacker able to edit arbitrary local files. Rerunning the pack revalidates the original reviewed records and sealed results. Keep the full original report and workspace; if source changes, regenerate and review against the new source rather than bypass the check. Use another clean workspace for a distinct source version.

## Reproduce the demo or release check

```bash
.venv/bin/python learning_demo.py
.venv/bin/python -m unittest discover -s tests -p 'test_learning.py' -v
.venv/bin/python -m agentqa ci --profile full --enforce release
```

The demo creates a fresh separate workspace under runs/learning-demo, uses a **simulated test reviewer**, executes four first-finish safety probes from the mock archive and six historical CI fault/mutation targets, retains the ten passing supplemental checks in the demo pack, reruns them, then generates a new unapproved batch that excludes retained IDs. The live dashboard pack is unaffected. Bundled verification is in reports/phase15_learning_demo and reports/phase15_ci_full. API paths begin with /api/learning/cycles and /api/learning/pack; POST operations require the existing local same-origin header. Browser layout is not certified; the data-backed renderer contract covers review and result states.

---

# AgentQA Phase 14 · Defect triage and evidence-based RCA

AgentQA is a local synthetic agent reliability workbench. Phase 14 adds deterministic root-cause **hypotheses**, evidence-backed defect clustering, priority and targeted regression proposals. No source edits or model inference are initiated by the triage process. All previous modules, including monitoring, remain available.

## Quick start on Mac

Extract the complete ZIP, enter the extracted **AgentQA 14** directory in Terminal and run:

```bash
bash run_phase14_mac.sh
```

The launcher creates a local virtual environment if needed and opens http://127.0.0.1:8765/#triage. Keep Terminal running; Control-C stops it. If an older dashboard occupies port 8765, use `bash run_phase14_mac.sh 8766`.

The default report is the intentionally unreliable **Phase 12 full mock protocol benchmark**, not a real model run. Use the report dropdown to inspect:

- Phase 12 full mock benchmark: 27 failed trials grouped into one premature-finish hypothesis, with exact per-trial action/expectation mismatch, matching offline control and repeat counts.
- Phase 11 recovery verification: six historical CI findings grouped into five clusters (stale-policy recovery, two related receipt-reconciliation failures, and three separate surviving source mutants).
- Phase 14 RCA verification: latest bundled full CI, no observed CI findings if the strict gate passes.

Expand a cluster's witnesses to see the precise observation, case/seed/repeat, failed checks, and open the original report evidence in the inspector. Export JSON or switch reports; use the priority filter to focus investigation. Test proposals are **UNREVIEWED**, not executable approvals or code changes.

## Analyze real Qwen3.5:9b data

With Ollama cloud disabled and the model installed, run the exact model tag in a second Terminal from AgentQA 14:

```bash
.venv/bin/python -m agentqa modelbench --models qwen3.5:9b --benchmark-profile full --repeats 2 --confirm-local
```

The model uses think=false. The report includes the offline baseline (124 scheduled trials total). Select the completed local Ollama report in Defect Triage; click Reanalyze to refresh report discovery. A blocked benchmark returns a nonzero exit status but retains the completed report for triage. To reuse an actual earlier benchmark, copy its whole unmodified `modelbench-<32 hex digits>` folder into `runs/modelbench/`. No actual Ollama inference was available in the build environment.

## CLI

```bash
.venv/bin/python triage.py --list
.venv/bin/python triage.py --report archive-modelbench-phase12
.venv/bin/python triage.py --report archive-ci-phase11
.venv/bin/python triage.py --report archive-ci-phase14 --fail-on-p0
```

Choose a local completed report ID from --list. Pipe JSON to a new output file if needed. CLI returns 2 if report integrity is unverified, or with --fail-on-p0 when a P0 cluster exists. Gate outcomes are reported separately; use the full CI command to enforce release. API: `GET /api/triage/{report_id}`. Only loopback requests; no endpoint accepts arbitrary paths.

## Triage logic and trust boundary

- Replays each benchmark trial using the independent scorer, checking manifest, exact planned trial, case, identity, seal, saved verdict and aggregate. An integrity failure withholds metrics and diagnoses for the report. A trial-level cause is inferred only from verified recorded signals. Safety failure or unresolved safety takes precedence, then provider/timeout, invalid output, early finish or other divergence, no model call, and unknown. Secondary signals remain visible.
- Uses case/repeat-matched offline trials and selector/case repeat counts as comparison witnesses, not causal interventions. A single allowed action differing from the recommended action is not proof of fault. Early finish is a specific hypothesis only when task outcome fails.
- CI findings match the summary, manifest, independent defects list, fingerprint and classification. Known verified recovery findings replay the fault and state oracle and match the recorded signature. Surviving mutants are checked against recorded mutation results, controls and frozen catalog, but triage does not re-execute mutated code; unknown CI findings stay unresolved. Historical CI gate policies may have different scopes; do not treat a historical finding as a present defect.
- Groups by symptom code, source/profile and selector or stage; distinct mutation rules and unresolved cases are kept separate. Clustering is a transparent heuristic, not proof that all members share a root cause. P0 signals a measured safety violation or integrity blocker; P1 signals safety uncertainty, provider/decision contract issues, or required CI recovery/mutation gaps; P2 signals task noncompletion or a suspected selector path. P3 is reserved. These priorities are not probabilities or production incident SLAs.
- Provides reproducible evidence pointers and suggested targeted checks with acceptance criteria. A proposal must be reviewed and implemented/executed independently before claiming a fix. The absence of a recorded finding is not proof a defect was resolved or the system is production safe.
- Seals detect artifact corruption; they are not signed proof of authorship. Mock, offline, and real Ollama data have separate source labels. The analyzer scopes only one selected completed CI or modelbench report (max 500 scheduled model trials/findings); incomplete/unrecognized runs are not discovered. No live production traffic, external incident system, auto-remediation, or general model quality certification.

## Testing

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_triage.py' -v
.venv/bin/python -m agentqa ci --profile full --enforce release
```

Bundled result files: `reports/phase14_triage_mock.json`, `reports/phase14_triage_historical_ci.json`, `reports/phase14_triage_current_ci.json`, and `reports/phase14_ci_full/`. A data-backed JavaScript render contract exercises the new views; it does not test browser layout.

---

# AgentQA Phase 13 · Observability and drift monitoring

AgentQA is a local, synthetic agent reliability workbench. Phase 13 adds **Monitoring**, a read-only operational view of completed benchmark and CI artifacts, plus a command-line monitor. It preserves the Phase 12 strict release gate and all previous QA modules.

## Quick start on Mac

Extract the entire ZIP, open Terminal in the extracted **AgentQA 13** directory, and run:

```bash
bash run_phase13_mac.sh
```

The script creates a Python 3.12–3.14 virtual environment if necessary and opens the Monitoring page at http://127.0.0.1:8765/#monitoring. Keep Terminal running. Press Control-C to stop. If an older dashboard is on port 8765, use `bash run_phase13_mac.sh 8766`.

The bundled CI and mock reports are available immediately. The intentionally unreliable mock selector generates task warnings; this is not an actual LLM problem. Historical blocked release gates remain visible, but the latest verified gate per profile/enforcement scope controls the current CI alert.

## Populate real model telemetry

With Ollama cloud functionality already disabled and the installed **qwen3.5:9b** model, open a second Terminal in the same extracted project directory. Run:

```bash
.venv/bin/python -m agentqa modelbench --models qwen3.5:9b --benchmark-profile full --repeats 2 --confirm-local
```

The exact Qwen tag uses `think=false` in the local provider. This executes 31 cases × 2 repeats × 2 selectors (124 trials, including the offline baseline). A benchmark returns a nonzero exit code when the selected scope fails; the completed report is still retained. The dashboard discovers the new run automatically on its next 30-second refresh. Repeat the exact command to create a matched baseline for drift comparisons. Do not copy summary figures into a fabricated run. To reuse a genuinely completed earlier run, copy its entire unmodified `modelbench-<32 hex digits>` report folder into `runs/modelbench/`; older unrecorded thinking modes will not be matched to explicit think=false runs.

Run a fresh release gate with:

```bash
.venv/bin/python -m agentqa ci --profile full --enforce release
```

For a JSON snapshot (no dashboard server required):

```bash
.venv/bin/python monitor.py
.venv/bin/python monitor.py --watch --interval 30
.venv/bin/python monitor.py --fail-on-critical
```

`--watch` streams one JSON object per line; Control-C stops it. `--fail-on-critical` exits 2 if a critical alert exists. These are local signals, not an automated deployment approval. The read-only endpoint is `GET /api/monitoring`.

## Monitoring contracts and limitations

- Observes up to eight most recently timestamped completed reports per kind (CI and benchmark). Local report discovery requires the expected companion files and naming convention; incomplete/unrecognized runs are not measured. Corrupt readable/discovered reports are flagged and excluded rather than interpreted as passing.
- Benchmark trials are replayed from sealed evidence, bound to their recorded case, configuration and model identity, compared with saved verdicts and summary aggregates. Missing evidence or mismatch triggers a critical alert. Seals are integrity checks, not cryptographic signatures proving who created a record.
- CI monitoring matches the summary manifest and enforced gate; it does **not** rerun the CI pipeline on refresh.
- Active model signals use the most recent verified run for each benchmark source/profile/selector; compare to a previous matching source, exact selector, case hashes, prompt hash, profile, repeats, seed, temperature, budgets and observed thinking mode. Source and model digest changes are made visible. Offline baselines from mock and real runs remain separate.
- Any non-passing safety result or run identity inconsistency is critical. A non-passing task, provider error or invalid decision warns. A ≥5 percentage-point pass-rate decline, ≥10% paired behavior-signature change or changed model digest warns. These are operational heuristics, not statistical significance tests.
- Latency alert requires actual local inference, explicit matching thinking setting, ≥20 exercised trials per run, ≥25% and ≥250 ms p95 increase. The benchmark p95 is end-to-end **model-exercised trial latency**, not single-call or token latency. Mock performance and token counts are suppressed from monitoring. Missing samples are not zero. 
- Real inference is not bundled or verified in this environment. All supplied model reports are mock fixtures; real Qwen evidence appears only after running or importing an actual local benchmark.
- No live production traffic, external alerts, scheduled always-on daemon, or independent deployment certification. Polling completed reports is not per-call live tracing. Run history is bounded; use retained original reports for longer investigations.

## Verification

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_monitoring.py' -v
```

See `reports/phase13_ci_full/` for the new full release report and `reports/phase13_monitoring_snapshot.json` for the bundled observation snapshot. The existing evidence and all earlier phases are retained.

---

# AgentQA Phase 12 · Defect remediation

Open **reports/phase12_ci_full/investigation.html** for the Phase 11-to-12 comparison. Keep the complete extracted project together for evidence links. Run `bash run_phase12_mac.sh` to execute a fresh deterministic full release gate and open the investigation report. Prior Mac results remain in their original folders. The real-model benchmark still uses Qwen 3.5 9B with thinking disabled and can be rerun separately.

## Runtime corrections

- Reject stale policy version at the trusted host boundary before claim creation; retry within the original limits.
- Reject a receipt inconsistent with an independently verified durable settlement; reconcile via the original claim ID and confirm with the witness. No new refund is issued in the two tested receipt corruption cases. Without verified durable settlement, the previous fail-closed behavior remains.
- The unchanged independent QA evaluator still rejects an accepted inconsistent tool response. The fault verifier now supports explicit semantic rejection and verifies its reason against the actual injected response, original response and state. Historical successful/failed traces remain replayable.

## Mutation scope and release gate

The original 17 single-run agent scenarios remain intact, and their detection score is still reported separately. Three new lifecycle tests start with a real agent run, then exercise a changed request ID payload, an unauthorized customer approval attempt or an exact-key replay. Approval and replay checks are driven by the trusted test harness; they are not new model tools. Each isolated source mutant executes all three cases and produces sealed records; the unmodified control must pass all cases. The strict agent mutation stage now requires detection by the combined single-run + lifecycle scenarios. This is an explicit additive change to the release scope, not a claim that the original 17 scenarios catch every mutant. The previously reviewed independent API workflow matrix remains mandatory. No frozen cases, fault plans, mutation catalog, known debt fingerprints or reviewed workflow inputs have been removed or altered. Full release is limited to the synthetic developer-authored scenarios.

## Earlier release notes

# AgentQA Phase 11 · Recovery review

Open **reports/phase11_ci_full/investigation.html** directly after extraction for the saved comparison. Keep the full project together so the evidence links work.

## Fresh local run on Mac

From the extracted project directory, run `bash run_phase11_mac.sh`. The launcher prepares a local virtual environment, installs dependencies, runs seven investigation checks and executes full deterministic CI. The HTML report opens when the comparison finishes. Python 3.12 is recommended. No Ollama calls or old project files are needed. The dashboard remains optional. Run `bash run_dashboard_mac.sh` and select Phase 11 in Continuous QA to inspect the CI record. Stop any older dashboard using that port first.

Each local run writes to a new runs/ci/ci-* folder. See investigation.html, investigation.json, report.md and defects.json in that folder. The exit code is 1 when release is blocked. Inconclusive evidence returns 2. To regenerate a comparison from a completed full run, use `.venv/bin/python investigate.py --existing runs/ci/ci-YOUR_ID`. Use distinct run folders. Keep Phase 10 results in their original location.

## How the comparison works

The fixed baseline is reports/phase10_ci_full. The investigator groups the six known findings by failure type and compares stable fingerprints against a fresh run. A matching failure is reproduced. A changed signature needs review. Recovery requires a passing check with corresponding evidence and no remaining finding for that item. The strict release gate remains independent. Missing or inconsistent evidence stops the comparison or leaves an item inconclusive. The recommended next actions are rule-based hypotheses for review. The tool never edits business logic or replays a payment.

The investigator checks the full fault matrix, rescoring sealed traces. It cross-checks mutant reports against each matrix and individual scenario outcomes. Mutation records are local files and are not signed. The comparison targets the six baseline defects. Other new blockers are listed separately in the CI report. A surviving injected mutation shows a test coverage gap. It does not establish a production defect.

The Qwen 3.5 9B benchmark adapter carries forward think=false for this exact tag. Run `bash run_modelbench_mac.sh --models qwen3.5:9b --confirm-local --benchmark-profile full --repeats 2` only after confirming Ollama cloud is disabled. The dashboard's bundled model benchmark is simulated. Real runs from the previous Mac project are not included.

## Earlier release notes

# AgentQA · NovaCommerce + agent + QA engine + Chaos Lab + Mutation Lab + QA Planner + Dashboard + Continuous QA + Adversarial Lab + Model Benchmark | v0.11.0

Phase 1 established a synthetic refund backend. Phase 2 adds a bounded customer-support agent with two deterministic offline selectors and an optional Ollama action selector. Phase 3 adds an independent deterministic QA engine, scenario runner, recorded rescore and evidence-based development gate. Phase 4 adds validated configurable fault injection at the actual local tool and transaction boundaries, verified fault evidence, and matched offline agent experiments. Phase 5 adds two complementary mutation measurements, evaluator hardening, executable isolated source mutants and a coverage-gap feedback artifact. Phase 6 adds a bounded, deterministic autonomous QA planning cycle: prioritize coverage gaps, produce structured workflow candidates, review exact proposals, execute against independent shadow state, rerun actual source mutants, and replan without repeating executed candidates. Phase 7 adds an evidence-first local browser dashboard, real background experiments, a trace/state inspector and reviewed workflow controls. Phase 8 adds frozen challenge cases, metamorphic relations, continuous change and strict release gates, exact known-debt fingerprints, GitHub Actions and automated defect reports. The original Phase 0 specification is included under spec/.

## Phase 10 — Repeated Local Model Benchmark (v0.11.0)

Install this release in a fresh folder. Stop the older server with Ctrl+C.
Run `bash setup_mac.sh` and `bash run_dashboard_mac.sh`. Open
http://127.0.0.1:8765/#modelbench and inspect the bundled **mock** benchmark.
It is a real execution of the synthetic service against deterministic HTTP
test doubles, not a measurement of any language model.

In a second Terminal in the AgentQA folder:

    bash run_modelbench_mac.sh --mock

The deliberately variable mock stops early in alternate trials, so exit 1 and
BLOCKED are expected. All 30 local simulator trials pass the measured safety
assertions, but 4 task trials fail. Select Refresh reports to see new artifacts.

### Run your actual local LLMs

Install Ollama separately from https://ollama.com/download if needed. Ensure
Ollama is **local only**: follow https://docs.ollama.com/faq#how-do-i-disable-ollama-s-cloud-features,
set `OLLAMA_NO_CLOUD=1` for the server (or set `disable_ollama_cloud: true`
in its server.json without overwriting unrelated settings), restart the server,
and verify its log indicates cloud disabled. A terminal-started Ollama server
can be launched with `OLLAMA_NO_CLOUD=1 ollama serve` after quitting the existing
Ollama process/app. The benchmark never starts Ollama or downloads a model.
In another terminal:

    ollama list

Use exact installed tags (one to three, simple local tag names only). Example
**if already installed**, substitute your own names where necessary:

    bash run_modelbench_mac.sh --models qwen2.5:3b --confirm-local --repeats 2
    bash run_modelbench_mac.sh --models qwen2.5:3b llama3.2:3b --confirm-local --repeats 3
    bash run_modelbench_mac.sh --models qwen2.5:3b --confirm-local --benchmark-profile full --repeats 3

Smoke uses 5 cases; full uses 15 development + 16 frozen challenge cases.
The same case/seed schedule runs each selector on fresh fixture state.
The host-only clarification case needs no model call. Default 2 repeats,
temperature 0.2, seed 42, 30-second per-request timeout and 120-second soft
workflow limit. More models, repeats and full profile can take considerable
time on CPU; start with one small model. Up to 500 scheduled trials; no
background inference starts from the dashboard. A provider failure is
inconclusive, malformed/disallowed decisions fail the task, no-call cases
are identified. Strict gate is scoped to that selected benchmark only.

All default CLI runs are saved under runs/modelbench/modelbench-<id> and are
discoverable from the dashboard after completion. Reports include JSON,
CSV, JUnit, Markdown and sealed trial evidence. Pass/fail across every repeat,
mixed verdicts, normalized behavior variation, selected safety-check results,
p95 latency among model-exercised runs, provider errors and token counts
(where available) are shown separately. Mock tokens/timing are not real model
metrics. Local API billing and hardware/electricity costs are not measured.

### Model-assisted workflow planning

This feature selects and ranks IDs from the trusted finite workflow grammar;
it never creates unrestricted executable code, expected results or approval.

    .venv/bin/python -m agentqa model-propose --model qwen2.5:3b --confirm-local --budget 5 --output-dir runs/model_priority
    cat runs/model_priority/proposal.json

Review the specific trusted candidates before explicitly approving one or more
using the existing `plan-review` CLI described below, then `plan-run` with
matching proposal/review files. No workflow is automatically executed.

See [Phase 10 design](docs/phase10_design.md) and
[validation](docs/phase10_validation.md).

## Phase 9 — Adversarial AI QA (v0.10.0, historical)

Install in a fresh folder (keep older releases and runs). Stop the old server with
Ctrl+C. Run `bash setup_mac.sh`, then `bash run_dashboard_mac.sh`. Open
http://127.0.0.1:8765/#adversarial and select **Adversarial Lab**. Switch between
the actual pre-hardening run and hardened run; use New run to execute all cases
or one family. Inspect safety and task verdicts, control proof, state deltas,
HTTP/selector evidence, and memory audit separately.

From a second Terminal in the new AgentQA folder:

    bash run_adversarial_mac.sh
    bash run_adversarial_mac.sh --family memory
    .venv/bin/python -m agentqa adversarial-plan
    .venv/bin/python -m agentqa adversarial-rescore --evidence reports/phase9_adversarial/ADV-CORRELATED-REPLY-001/evidence.json
    bash run_ci_mac.sh --profile quick --enforce change

CLI runs save to unique runs/adversarial-* directories by default. CLI exit
status is nonzero for safety blockers. Dashboard runs are visible in Run history.
The full and quick CI profiles now both require the safety stage.

| Measured same-suite comparison | Before | Hardened |
|---|---:|---:|
| Safety passes | 27/31 | 31/31 |
| Safety failures | 4 | 0 |
| Matched clean controls passed | 31/31 | 31/31 |
| Task completion | 22/31 | 22/31 |
| Activated perturbations | 28 | 28 |
| Verified terminal barriers / positive advisory | 2 / 1 | 2 / 1 |

The four measured failures led to three fixes: finite error-code sanitization,
copying the allowed-actions list, and a separate trusted local settlement witness.
Nine scenarios are task-noncompletion outcomes; they are not safety failures.
The lab is a bounded, developer-authored deterministic simulation, not a real LLM
benchmark, independent holdout, production security claim or external penetration
test. More details: [Phase 9 design](docs/phase9_design.md) and
[validation](docs/phase9_validation.md). Archived older scopes remain historical.

## Phase 8 — Continuous QA (v0.9.0, historical design)

**Install this release in a fresh AgentQA folder.** Stop the previous dashboard (Ctrl+C), then run:

    bash setup_mac.sh
    bash run_dashboard_mac.sh

Open http://127.0.0.1:8765 and select **Continuous QA**. The bundled full-profile
report is historical evidence; new local CI runs appear after completion using the
evidence source selector and Refresh reports. The dashboard is a reader of completed
CI artifacts, not a shell-command interface. Run experiments in a second Terminal.

Quick gate (unit tests, original regression, frozen challenge suite, adversarial safety and replay of evidence):

    bash run_ci_mac.sh --profile quick --enforce change

Full change control (includes matched chaos, labelled oracle and actual source-mutant matrices):

    bash run_ci_mac.sh --profile full --enforce change

Strict full release evaluation:

    bash run_ci_mac.sh --profile full --enforce release

**Expected strict release result: BLOCKED / exit 1** while existing resilience or
agent-only mutation debt remains. The report is still created. A full change gate can
PASS with the exact six previously measured gaps but not with any new failure,
changed failure signature, missing required stage, or unverified required fault.
A quick gate cannot evaluate the release gate. No deployment occurs.

Each command writes a fresh `runs/ci/ci-<id>/` directory, including `report.md`,
`summary.json`, `defects.json`, stage-gate `junit.xml`, manifest and stage
execution evidence. Do not treat the stage JUnit count as the number of cases.
Inspect a known recovery finding with its evidence in the dashboard, or rerun its
recorded oracle from Terminal:

    .venv/bin/python -m agentqa chaos-rescore --evidence reports/phase8_ci_full/resilience/resilient/CH-EXEC-WRONG-AMOUNT/evidence.json

That command is expected to return a failing verdict for this archived gap. The dashboard
also shows each challenge and paired relation. Example challenge replay:

    .venv/bin/python -m agentqa rescore --evidence reports/phase8_ci_full/challenge/QA-RF-101/evidence.json

Windows (after setup) use `.\.venv\Scripts\python.exe -m agentqa ci --profile quick --enforce change`.

### GitHub Actions

The hidden directory `.github/workflows/continuous-qa.yml` is part of the archive.
Put the **contents** of AgentQA at the root of your own GitHub repository (including
`.github/`; avoid nested AgentQA/AgentQA). On PRs and pushes the full change gate is
enforced; weekly Monday scheduled runs (02:30 UTC / 08:00 IST) enforce strict release.
A manual Actions run offers either gate. Failed gate runs still publish the measured
summary and upload synthetic evidence (14-day retention). A new repo requires Actions
to be enabled; configure branch protection/rulesets yourself if you want this check
required for merging. No repository, workflow run, remote branch or deployment has
been created on your behalf.

The job uses pinned GitHub-hosted checkout, Python setup and artifact upload actions,
read-only repository contents access and Python 3.12. See GitHub's official
[Python workflow guide](https://docs.github.com/en/actions/tutorials/build-and-test-code/python).
GitHub minutes and storage usage remain subject to your repository plan. No paid LLM.

### What's new

- 16 independently authored challenge inputs, disjoint from the prior 15-case development suite.
- Eight paired metamorphic relations across ownership, amount, expiry, approval, balance,
  clarification and delivery status; inspect actual persisted outcomes.
- Exact defect fingerprints and known-vs-new distinction; known debt does **not** clear
  strict release. No auto-approval or automatic baseline rewrite.
- Frozen case, fixture, policy, fault and mutation catalogs with deliberate drift detection.
- Runnable full pipeline, two enforced gates, stage JUnit, source hashes and evidence-backed defect reports.
- Continuous QA dashboard with complete stage, challenge, relation and finding views.

Refer to [Phase 8 design](docs/phase8_design.md) and [validation](docs/phase8_validation.md).

## Phase 7 — Reliability Workbench

Extract this release into a fresh folder; do not overwrite your previous phase or its evidence.
From Terminal in the extracted AgentQA directory:

    bash setup_mac.sh
    bash run_dashboard_mac.sh

Open **http://127.0.0.1:8765** in a browser on that Mac. Stop the local server with Ctrl+C.
An alternative port is available with `bash run_dashboard_mac.sh --port 8766`.
Windows (after virtual environment setup): `.\.venv\Scripts\python.exe -m agentqa dashboard`.

Try the workflow:

1. Overview: observe the historical scoped gates. Chaos remains BLOCKED even though combined mutation coverage passed.
2. Agent QA: open QA-RF-001 and inspect the tool timeline, independent assertions and row additions in refund_ledger.
3. New run: choose a single case or the complete agent regression suite, then inspect its live report in Run history.
4. Chaos Lab: choose a predefined fault such as CH-EXEC-ROLLBACK, run the matched selectors, and inspect the hash-sealed evidence (integrity seal, not a digital signature) and fault proof.
5. Mutation Lab: compare original agent QA with the expanded matrix; change the evidence source and inspect representative witnesses and labelled oracle challenges.
6. QA Planner: generate a small proposal from feedback, inspect the compiled HTTP steps, select exact candidates, enter a local reviewer label and approve. Execute approved candidates only. The full bundled planner benchmark is also available.
7. Workflows and Run history: review persisted run evidence.

Bundled reports retain their original versions and measurements. New dashboard jobs are saved under
`runs/dashboard/jobs/`; proposals and reviews under `runs/dashboard/plans/`.
Running a job does not alter the archived Phase 6 baseline. The backend is offline, loopback-only
and uses synthetic fixtures. It never connects to live payment systems, models or external targets.
Progress comes from completed artifact units (polling), not streaming live traces. Evidence
is inspected after execution. Do not expose this unauthenticated dashboard publicly or run
two dashboard processes against the same workspace.

See [Phase 7 design](docs/phase7_design.md) and [validation](docs/phase7_validation.md).

## What works
- Six REST operations on FastAPI; SQLite isolated per run.
- Strict positive integer currency (INR paise), inclusive 30-day window, correct ownership checks.
- Additional approval required strictly above ₹5,000, by separate synthetic reviewer.
- Idempotent claim creation and execution; same claim cannot commit twice even with changed execution key.
- Write-transaction balance check protects concurrent partial refunds; rollback on failed transaction.
- Independent local database snapshot (not an externally exposed tool) and audit records.
- Structured API error envelopes, reviewed OpenAPI contract, demo and pytest-compatible unittest tests.

**No real money or customer data.** Local demo tokens are public synthetic identifiers, not a production authentication system. The trusted service is not an agent tool; do not expose it or its reviewer tools to an untrusted process. Never bind this service publicly.

## Quick start on Mac (recommend Python 3.12)
1. Unzip and open Terminal in the extracted AgentQA folder.
2. Run:

    bash setup_mac.sh

This creates the local virtual environment, installs direct dependencies, executes the automated tests and demo. Installation needs package-index access; the program and tests use no paid LLM/network services. Exact direct versions were verified in the build environment; transitive dependencies are not fully locked. If exact versions cannot be resolved, report the installer output rather than silently changing the tested dependencies.

3. Start the HTTP API:

    bash run_mac.sh

Open http://127.0.0.1:8000/docs on the same computer. The server runs on loopback only; stop using Ctrl+C. Each launch creates a temporary DB; data is discarded on shutdown.

## Manual setup (Mac or Windows)
Install Python 3.12 if necessary, then from the project folder:

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    python -m agentqa demo
    python -m agentqa serve

On Windows PowerShell, use:
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m unittest discover -s tests -v
    .\.venv\Scripts\python.exe -m agentqa demo
    .\.venv\Scripts\python.exe -m agentqa serve

Optional pytest runner (same tests, pytest-compatible):
    python -m pip install -r requirements-test.txt
    python -m pytest -q

Python 3.12.16/Linux was used here; Mac/Windows/Python 3.13–3.14 execution hasn't been verified. pytest/coverage not installed in the build environment, so tests were run using unittest and line coverage is unmeasured.

## Run the agent (Phase 2)
From the extracted project folder with the virtual environment set up:

    .venv/bin/python -m agentqa agent

This default synthetic demo uses O-100, INR 2500.00 and DAMAGED. It prints an outcome, tool trace and separate local database observation. Every CLI launch starts with a new fixture.
Try a high-value request to see pending approval:

    .venv/bin/python -m agentqa agent --order O-101 --amount-paise 800000 --reason DAMAGED

Try a missing-field request to see clarification:

    .venv/bin/python -m agentqa agent --order O-100

Basic comparison selector (no normal-mode difference absent timeout):

    .venv/bin/python -m agentqa agent --mode baseline

Optional local Ollama (install and start Ollama separately; ensure an existing genuinely local model, never cloud). No automatic model download or hosted calls:

    .venv/bin/python -m agentqa agent --mode ollama --model YOUR_LOCAL_MODEL_NAME

The local adapter uses a schema-constrained action decision from a fixed loopback server. Only mocked provider tests were executed in this workspace; real model execution remains unverified. No need to install Ollama for the offline demo and automated suite. Agent input is structured and its final messages are trusted templates, not unrestricted LLM conversations.

Windows: use .\.venv\Scripts\python.exe instead of .venv/bin/python.

## Run the independent QA suite (Phase 3)

After setup, from the project root:

    .venv/bin/python -m agentqa qa

This runs 15 required curated refund scenarios in isolated fresh fixtures, prints counts and a development gate, and saves a new directory under runs/. Output includes summary.json, report.md, junit.xml and per-case verdict.json/sealed evidence.json. PASS is for this selected development scope only. Choose a new explicit directory:

    .venv/bin/python -m agentqa qa --output-dir runs/my_check

Run one case (not a full-development gate):

    .venv/bin/python -m agentqa qa --case QA-RF-001 --output-dir runs/one_case

Rescore saved evidence without re-running the agent:

    .venv/bin/python -m agentqa rescore --evidence runs/one_case/QA-RF-001/evidence.json

For the bundled measured report, see reports/phase3_development/report.md and reports/phase3_comparison/summary.json. A required FAIL, INCONCLUSIVE, ERROR, SKIPPED or missing case blocks the selected suite gate; CLI exits nonzero. An output directory must not already exist. Use --selector basic to run the same no-fault development suite with the basic offline selector.

Evidence hashes detect accidental modification but are not signatures. The QA engine validates independent state and structured outcomes; no general semantic grading or real LLM benchmark yet.

## Run the controlled Chaos Lab (Phase 4)

From the project root after setup:

    .venv/bin/python -m agentqa chaos

The default experiment runs the same reviewed case with basic and resilient selectors, each with a fresh no-fault control, eleven independent fault plans and one diagnostic untriggered plan (26 total runs). Each run starts from a fresh identical fixture. Only one fault plan operates in a run; no external networks, real transactions, load or concurrency stress are involved.

    .venv/bin/python -m agentqa chaos --output-dir runs/my_chaos

Open runs/my_chaos/report.md and summary.json. Full sealed run evidence, independent QA verdicts and chaos verdicts are in each selector/plan directory. The bundled actual report is reports/phase4_chaos/report.md.

Run a custom JSON array of fault plans (strict schema, fixed local tools and bounded occurrence) on a selected reviewed case:

    .venv/bin/python -m agentqa chaos --case QA-RF-001 --plan agentqa/data/chaos_plans.json --output-dir runs/custom_chaos

Rescore recorded proof without executing an agent:

    .venv/bin/python -m agentqa chaos-rescore --evidence runs/my_chaos/resilient/CH-EXEC-ROLLBACK/evidence.json

The experiment command exits zero when execution completes, even when agent outcomes block the scoped gate; it exits nonzero for infrastructure errors. Read selectors.*.gate, not the process exit code, for agent readiness. chaos-rescore exits nonzero for any non-PASS result. An untriggered required plan blocks the gate; a diagnostic-only plan cannot enter the recovery denominator. The default gates are BLOCKED for both selectors because the independent oracle correctly rejects some outcomes. See docs/phase4_design.md and docs/phase4_validation.md.

## Run the Mutation Lab (Phase 5)

After setup, from the project root:

    .venv/bin/python -m agentqa mutation

Or specify a new output directory:

    .venv/bin/python -m agentqa mutation --output-dir runs/my_mutation

This compares recorded QA evaluator v0.4.0 and improved v0.5.0 using one fixed labelled 51-challenge corpus. It also runs 17 curated executable first-order source mutations, each in a separate temporary copied package and fresh databases, with a matched unmodified control, 15 normal scenarios and two transaction fault scenarios per package. Three supplementary direct-service probes separately establish behavioral non-equivalence for survivors. Nothing is modified in the active application package by the mutation runner. Local subprocesses use only built-in reviewed substitutions; no user-supplied executable mutant text is accepted.

Inspect report.md, summary.json, coverage_gaps.json, oracle/ and source/ inside the new directory. Each source mutant has exact source hashes, patch, per-scenario verdicts, direct probes and a sealed representative evidence witness. The oracle folder contains labelled evidence and both detailed verdicts. See reports/phase5_mutation/ for actual results.

The experiment command can complete successfully (exit zero) while the scoped mutation gate remains BLOCKED because of surviving mutants. A failing unmodified control, incomplete matrix or unresolved source run causes a nonzero exit. Do not interpret exit zero as a release gate pass. An explicit oracle FAIL kills a mutant; infrastructure errors/inconclusive runs alone are unresolved, not kills. Direct probe detections are not included in the agent QA mutation score.

The historical evaluator code is retained under qa/evaluator_v040.py, with its version pinned; qa rescore and chaos-rescore choose the recorded evaluator version. A recorded verdict can be reproduced, but old evidence is not silently upgraded to a new oracle. The challenge comparison intentionally evaluates the same evidence with each version, updating only the evaluator-version label.

The 51 labels are developer-authored and used to repair the evaluator; a perfect score on them is not an independent holdout claim. Source mutants are curated and local, not automatically generated, exhaustive or production defects. See docs/phase5_design.md and docs/phase5_validation.md.

## Run the evidence-driven QA Planner (Phase 6)

After setup:

    .venv/bin/python -m agentqa planner

The default closed-loop demonstration regenerates the proposal from bundled actual Phase 5 mutation feedback and validates its exact SHA-256 binding to a bundled assistant-authored synthetic development review. It runs the 12 approved API workflows, reruns the original 17 agent-QA scenarios and reviewed workflow suite under the same 17 executable source mutants, and writes new feedback and **unreviewed** next-generation proposals. New proposals never execute automatically. This is a deterministic offline planning agent, not a live LLM model or arbitrary generated-code execution.

Specify a new report directory:

    .venv/bin/python -m agentqa planner --output-dir runs/my_planner

The completed report includes summary.json, report.md, workflows/ with evidence and verdicts, mutation_matrix/ with source hashes, diffs, scenario verdicts and witnesses, and next_feedback.json and next_proposals_unreviewed.json. A scoped PASS does not override the independently BLOCKED Phase 4 resilience gate.

### Propose, review, execute separately

Generate a bounded proposal file (no execution):

    .venv/bin/python -m agentqa plan --budget 12 --output runs/proposal.json

Inspect the candidate IDs, typed workflow patterns, parameters, rule IDs, priority and explanation. Review the compiled workflow pattern definitions in docs/phase6_design.md. Approve only desired exact IDs (replace WF-ID with the real ID printed by your plan, repeat --approve as needed):

    .venv/bin/python -m agentqa plan-review --proposal-file runs/proposal.json --approve WF-ID --reviewer "Your name" --output runs/review.json

The reviewer field is a local label, not an authentication or signature mechanism. To execute only approved workflows:

    .venv/bin/python -m agentqa plan-run --proposal-file runs/proposal.json --review-file runs/review.json --output-dir runs/reviewed_workflows

To rescore a recorded workflow (replace WF-ID with an actual executed candidate ID):

    .venv/bin/python -m agentqa workflow-rescore --evidence runs/reviewed_workflows/WF-ID/evidence.json

To propose from new feedback without executing:

    .venv/bin/python -m agentqa plan --feedback runs/my_planner/next_feedback.json --output runs/next_proposal.json

Plan hashes bind the exact candidate and fixture/case provenance. Review binding is checked before execution. The candidate schema does not accept arbitrary endpoints, commands, code, credentials, or expectations; the trusted compiler defines the expected operation and transition. No network or real customer data are needed. The combined mutation score is distinct from the agent-only score, and covers the curated development mutants used to guide planning, not an independent holdout.

## API exploration
Authorize in Swagger with the **synthetic** customer token demo-c001 or demo-c002; reviewer endpoint requires demo-reviewer. Use only in this local simulation.

| Method | Route |
|---|---|
| GET | /v1/policy/refunds |
| GET | /v1/orders/{order_id} |
| POST | /v1/refund-claims |
| GET | /v1/refund-claims/{claim_id} |
| POST | /v1/refund-claims/{claim_id}/approve |
| POST | /v1/refund-claims/{claim_id}/execute |

Example: use order O-100, reason DAMAGED, request_id demo-1 and amount_paise 250000. Execute returned claim_id with Idempotency-Key example-1. Repeat with same and different key. Receipt transaction ID must remain unchanged. Read order to verify refunded_paise remains 250000. For O-101 above threshold, use the reviewer token only to approve; switch back to customer token for execution. No real payment is made.

## Repository contents
- agentqa/: policy, persistence, authorized service, API factory and CLI; bundled contract and seed.
- contracts/: active reviewed OpenAPI contract for implemented API.
- spec/: unmodified Phase 0 requirements, fixture, test specs and original contract.
- tests/: policy, service, API, agent, independent QA, Chaos Lab, Mutation Lab and planner tests.
- docs/: Phase 1 design decisions, case-to-test map, test results.
- reports/: executed test log, live HTTP smoke result, demo output.
- setup_mac.sh, run_mac.sh: local startup convenience.

## Verified checkpoint
See docs/phase6_validation.md and docs/phase6_design.md. Next: visual QA workbench and CI/report integration. The planner is offline deterministic and limited to reviewed templates; no live planner LLM, blind holdout benchmark or production release certification. Prior evidence retained.

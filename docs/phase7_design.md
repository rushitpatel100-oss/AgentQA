# Phase 7 — Evidence-first local dashboard

## Architecture

Browser (vanilla HTML/CSS/JS, local assets) → loopback FastAPI → validated experiment dispatch →
single-worker background queue → original QA / Chaos / Mutation / Planner engines → immutable-in-UI report artifacts.

The read API provides allowlisted archived and completed workspace reports and item-level evidence.
It verifies canonical SHA-256 envelope digests before showing trace or independent persisted-state
diffs. A matching digest detects accidental modification but is not a signature or proof the machine
is trustworthy. Report summaries and separate verdict records are not individually sealed; the
integrity label applies only to the evidence envelope. Combined matrix items without a saved
representative workflow witness display UNAVAILABLE rather than invented evidence.

## Requirements and design choices

- Existing FastAPI, Pydantic, HTTPX and Uvicorn dependencies; no JavaScript build tool, paid API, external images or CDN.
- Historical baselines are read-only in the UI and explicitly labelled. Live experiments use fresh local fixtures and separate directories.
- Queue bounded to three pending/running jobs and one worker; progress counts completed artifact units. COMPLETED describes execution, not a passed gate. Failed/interrupted runs remain visible and have no complete report. Restart marks unfinished jobs interrupted.
- Only packaged reviewed scenarios, packaged fault plans and finite workflow candidates are allowed. No arbitrary Python, shell command, host or path inputs.
- Plan review binds exact candidate IDs and plan hash. Approved IDs are validated by the trusted workflow compiler before execution. Reviewer names are informational.
- Localhost binding by launcher, Host and same-origin mutation checks, explicit mutation header, CSP, path containment, JSON size limit. These are local safeguards, not production-grade authentication or isolation. Do not publish the server.
- Responsive CSS, semantic navigation/buttons, labelled controls, keyboard-operable native dialogs, text status badges; visual compatibility and accessibility audits remain to be performed.

## API surface

GET /api/config, /api/reports, /api/reports/{id}, /api/reports/{id}/items/{item},
/api/jobs, /api/jobs/{id}, /api/plans, /api/plans/{id}.
POST /api/jobs, /api/plans, /api/plans/{id}/review (same-origin, X-AgentQA-Local: 1).
The API does not accept live model credentials or user-supplied targets.

## Next phase

CI/CD reproducibility and machine-readable quality gates, blind holdout cases beyond the
mutants used for development, browser automation against the dashboard, additional fault
recovery remediation, optional local LLM evaluation as a separate clearly scoped run mode.

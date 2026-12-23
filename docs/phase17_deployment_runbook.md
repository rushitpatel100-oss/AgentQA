# AgentQA deployment readiness runbook

## Preconditions

- macOS or Linux, Python 3.12–3.14, dependencies installed from requirements.txt. The staging runtime checks exact direct dependency versions. This is not a fully locked transitive environment or vulnerability scan.
- Fresh full strict release CI report bound to the exact source and historical fixture inventory.
- Candidate prepared, locally reviewed, and approved ZIP exported by Release Management. SHA-256 binds the current record and exported artifact; this is integrity evidence, not a signed identity or secure supply-chain attestation.
- Enough local storage for two temporary extracted copies (allow at least 500 MB free). No cloud keys or model downloads are needed.

## Rehearsal contract

| Step | Evidence and acceptance |
|---|---|
| Artifact preflight | Verify the copied exact approved ZIP, member hashes, current strict synthetic gate and approval binding before extraction. |
| Blue startup | Independent process on an inherited OS-assigned loopback socket, fresh workspace, correct source/version and 200 LIVE / 200 READY. |
| Green startup | Same checks, distinct process, port and workspace. |
| Read-only API contract | Exact version and case roster; current report discoverable; initial job list empty; dashboard and JS served; reject write and nonlocal-host requests. |
| Promote | Local in-memory rehearsal pointer selects green only after both controls are ready. Recheck green readiness. No actual routing changes. |
| Inject failure | Flip only green's test readiness configuration; green continues 200 LIVE but must respond 503 NOT_READY. |
| Rollback | Verify blue ready before switching the pointer back; recheck blue liveness/readiness and unchanged empty queue. |
| Cleanup | Stop both ephemeral processes; confirm zero remaining child processes. |

Stages use the same version, not an old binary. The two-slot rehearsal does not verify real load balancing, migration rollback, persistent state, throughput under production workloads, disaster recovery, network security or real model inference. HTTP timings are individual local observations, not SLO certification.

## Failure response

- **Approved export rejected:** select the correct current CI report and re-review a fresh candidate. Never bypass the checksum or modify a sealed approval.
- **Startup blocked:** check Python version, pinned dependencies (.venv/bin/python -m pip install -r requirements.txt), free storage and local socket access. An older server on port 8765 does not affect the staging sockets, which are OS-assigned.
- **Readiness failed:** examine the observed/expected check and status. A 200 liveness response alone is not readiness.
- **Rollback target unhealthy or cleanup failed:** treat the rehearsal as BLOCKED. Investigate rather than declare it deployable. A crash of the parent process or OS-level kill is not a certified cleanup case.
- **Source changed:** run python -m agentqa ci --profile full --enforce release, prepare a fresh release candidate and explicitly approve/export again.

For a real deployment, separately establish authenticated release approvals, dependency locking and scanning, signed provenance, environment secrets management, load balancing, production data/migration and rollback strategy, monitoring/SLOs and operational ownership. This workbench deliberately does not implement public deployment or handle production credentials.

# Local performance experiment runbook

## Experiment design

The fixed reviewed policy is agentqa/data/performance_policy.json. Requests are issued to one temporary loopback process launched from an exact current locally approved ZIP, with a unique workspace. The harness uses a bounded thread pool with at most eight workers, a deterministic endpoint roster, a three-second socket timeout and a response-size bound. No external target, real transaction, arbitrary path or model is exposed.

The baseline and load cohorts use the same six request types in equal proportions. Capacity is not inferred from two worker settings. Measurements include Python client, server, JSON/asset transfer and local scheduling overhead; fresh connections are intentional. No cached connection pool, distributed traffic, GPU model inference or open-loop load is characterized. Use identical build, machine, Python version and background workload for a useful rerun comparison.

## Interpreting the gate

Availability and semantic correctness are independent. During degraded testing, six readiness requests are expected to return HTTP 503 NOT_READY, while the remaining 30 requests must return the correct healthy response. Therefore the service SLO is intentionally breached, but the test experiment must pass. The recovery cohort restores the flag and must demonstrate healthy responses and meet illustrative latency, throughput and availability targets.

Nearest-rank P95 and P99 for small cohorts are coarse observations. All attempts (including failed responses, expected 503 and transport failures) contribute latency. The SLO compares unrounded measured arithmetic. Throughput is attempted requests/cohort wall time. The budget is a count for each finite cohort rather than a rolling calendar-month production error budget. Do not treat observed local metrics as a hardware-independent SLA.

A fresh approval and export are required after source/policy changes. If the local environment misses the illustrative targets, inspect per-attempt evidence, background CPU/load, disk and dependency versions. Do not silently relax the policy, delete failed attempts or mark a blocked result as a pass. CPU/RAM profiling, live traffic routing, external load instrumentation and production capacity planning are outside Phase 18. On unexpected failure, cleanup is attempted and independently recorded; hard parent/OS termination is not certified.

The dashboard displays the separate synthetic release gate and performance experiment. Historical runs are retained locally and replay-checked. The bundled demo uses actual loopback traffic and a simulated audit reviewer only; it does not perform a live approval or deploy production traffic.

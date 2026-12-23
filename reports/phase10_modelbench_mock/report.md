# Repeated selector benchmark

Mock protocol measurements, no model inference

Gate: BLOCKED

| Selector | Source | Passed / scheduled | All repeats passed | Mixed verdict cases |
|---|---|---:|---:|---:|
| offline-resilient | offline | 10/10 | 5/5 | 0 |
| mock-follow:latest | mock | 10/10 | 5/5 | 0 |
| mock-variable:latest | mock | 6/10 | 1/5 | 4 |

Performance includes model-exercised trials only; no-call host barriers are separate. Missing token counters are unavailable, not zero. Mock token/duration fields are fabricated test-double values, not LLM measurements. Local electricity/hardware cost not measured. No cloud billing inferred.

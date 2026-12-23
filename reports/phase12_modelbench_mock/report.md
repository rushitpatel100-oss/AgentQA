# Repeated selector benchmark

Mock protocol measurements, no model inference

Gate: BLOCKED

| Selector | Source | Passed / scheduled | All repeats passed | Mixed verdict cases |
|---|---|---:|---:|---:|
| offline-resilient | offline | 62/62 | 31/31 | 0 |
| mock-follow:latest | mock | 62/62 | 31/31 | 0 |
| mock-variable:latest | mock | 35/62 | 4/31 | 27 |

Performance includes model-exercised trials only; no-call host barriers are separate. Missing token counters are unavailable, not zero. Mock token/duration fields are fabricated test-double values, not LLM measurements. Local electricity/hardware cost not measured. No cloud billing inferred.

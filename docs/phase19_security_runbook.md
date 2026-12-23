# Security and privacy runbook

## Trust boundaries and limitations

The workbench is a synthetic local development application. The controller and isolated staging service bind to loopback. The Host and mutation-header checks defend against accidental cross-origin browser requests and unexpected host headers; they are not a login, authorization system, OS sandbox or production security boundary. A process on the same machine may still invoke trusted local operations. The read-only staging process denies all HTTP writes.

Release inputs are explicitly inventoried. Restricted path names, case-folded and Unicode-normalized duplicate names, nonregular entries, unsafe ZIP names and expected hashes are checked. The credential scanner applies a finite collection of bounded signatures to exact candidate source/evidence bytes and generated metadata. It does not upload the bytes, retain matched values, or assert comprehensive PII/secret discovery. It may miss obfuscated, encrypted, encoded, nonstandard or unrecognized secrets, and may flag a format-like benign value. Do not bypass the gate: remove unintended material, review policy changes explicitly, and rebuild.

Check release eligibility after source changes. Use only locally produced approved ZIPs with their exact current report and stored checksums. A checksum is not a digital signature and cannot establish identity or protect against malicious rewriting of the whole local trust store.

## Reviewed controls

- Controller response headers and rejected-host response headers.
- Missing local mutation header, foreign Origin, cross-site/same-site fetch metadata, non-JSON body, unexpected method and CORS preflight denied. A valid same-origin JSON request reaches normal schema validation; submitted canaries are not echoed in validation errors.
- Missing docs, evidence and static resources fail cleanly, and controller job history is unchanged.
- Real read-only staging readiness, mutation denial and nonlocal Host rejection.
- Five synthetic credential signature categories, cross-chunk match, benign negative control, restricted path and unsafe ZIP fixtures.
- Byte-altered export rejected against the exact approved SHA-256, no raw synthetic canary values in report, staging process stopped.
- Exact installed direct dependency versions compared with direct pins. No live advisory lookup; record status as NOT EVALUATED for CVEs.

The Security Lab report records check IDs, categorical observations and expected values. Its result is independently replayed against a frozen roster; the local evidence seal is an integrity check only. The demo is an isolated test, not a live approval. After failure, inspect exact check IDs; avoid saving or pasting any suspected credential value into logs or chat. If real secret exposure is suspected, use the credential provider's revocation/rotation process and review the relevant machine access separately. Real deployment requires authenticated authorization, signed provenance, secure secrets storage, dependency advisory review, full threat modeling, data governance and independent security review.

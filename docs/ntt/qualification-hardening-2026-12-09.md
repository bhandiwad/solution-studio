# Operations hardening qualification — 9 December 2026

This supplements the domain-v2 qualification. Domain v3 separates the durable
worker identity from human business roles and adds scope-aware launch checks.

## Automated verification

- Backend: **1,237 passed, 14 skipped**, against isolated PostgreSQL with the deployed
  AgentFabric interfaces and D2 v0.9.0. Skipped opt-in provider/large-workbook checks
  are not counted as passes.
- The clean 24-VM import-to-quote journey passed separately in **both planning and
  production mode**. Production used synthetic identity/commercial contracts and
  a CPQ simulator; these are not NTT-approved data or a live Oracle connection.
- UI: **173 passed**, TypeScript passed. Four installer tests passed. Python syntax,
  whitespace checks and application manifest verification passed.
- The broader suite includes 150-VM/DR review invalidation, role approvals, discounts,
  proposal exports, RFP/context paths, sync recovery and CPQ idempotency/readback.

Focused additions verify service-account revocation, original-actor preservation,
reviewer exclusion, cross-tenant denial, lease/heartbeat renewal, immutable server
launch scope, optional connector classification, owned failure signals, and absence
of document/credential content in monitoring. Exporter tests prove database errors
return 503 instead of stale healthy data; missing, invalid or future backup evidence
never becomes a successful backup signal.

## Deployment rehearsal

A fresh hosted database dump was restored into a disposable database. Domain v3,
AgentFabric's release migration and the worker-provisioning helper succeeded.
Opportunity and release row counts/content hashes were unchanged. Provisioning
was repeated to prove idempotency; the service principal had a dedicated operations
grant, no human role and no reviewer assignment. The disposable database was removed.

The initial rehearsal caught source-file permissions in the image. The image copy
permissions were corrected and the successful rehearsal repeated before rollout.

## Qualification limits

This is application qualification, not NTT enterprise acceptance. NTT must confirm
SSO/group mappings, approved rates/terms and in-scope integration contracts. Actual
pager delivery, off-VM recovery, agreed concurrent-user capacity and independent
penetration testing require the agreed production environment and responsible teams.
The GitHub integration workflow requires an approved immutable host image and registry
access; local test evidence does not establish a successful remote workflow run.

## Hosted verification

The v3 migration and dedicated worker upgrade completed on the Solution Studio VM.
Pre/post opportunity and released-quote hashes matched. The API and operations worker
reported healthy; a real queued context extraction completed under its original
actor. Four concurrent authenticated reads of the existing approved 24-VM proposal
completed in **2.18–2.51 seconds**. This bounded check is not an NTT load-test SLA.

The live readiness report passes relational integrity, migration, worker and queue
checks. For assessment scope, six optional connector checks are outside scope; the
two blocking configuration inputs are enterprise identity and approved prices. The
existing failed synthetic CPQ attempt remains visible as an out-of-scope warning;
no real Oracle connection or successful quote delivery is asserted.

The monitor is bound to VM loopback only. It reports a live worker, zero queue delay,
zero expired leases and the completion time of the actual scheduled backup script.
The documented restore procedure succeeded against a disposable database. Backups
are still local to this VM; no off-VM recovery or alert receiver is claimed.

Chrome exercised Operations and scoped readiness through the canonical Vercel URL.
The checks displayed correctly and no browser console errors were observed.
CareerCalling container IDs/start times were unchanged, its public endpoint returned
HTTP 200, and previously stopped AgentFabric services stayed stopped.

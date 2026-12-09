# Local qualification — 9 December 2026

This records executable evidence for the version-2 data model and durable operations.
No deployed application, live tenant database or external customer system was changed.

## Full regression suite

The full backend suite completed with **1,219 passed and 13 explicitly skipped**
in isolated PostgreSQL. RFP database acceptance was enabled. Skips covered the
separately run clean24 journeys, the optional 85-VM journey, harness/scoped-provider
qualification and configured live-model paths. They are not represented as passes.
A subsequent focused run passed **14 readiness tests**, including the final rate-expiry check. Both final planning/production release journeys passed separately.

Frontend: **170 checks passed**, TypeScript passed, and **4 installer tests passed**.
Python compilation, payload integrity and the qualified-host installer dry run passed.
These are local checks; the new GitHub integration workflow has not been run remotely.

## Complete application journeys

- **24 VMs, planning and production:** inventory import, real calculations, architecture
  and rule checks, owned evidence, independent role approvals, immutable release and
  exact CPQ readback. Production uses an explicitly synthetic approved-rate contract,
  not NTT-approved commercial data.
- **150 VMs with DR:** source quantities retained, migration/ROI assessment, DR added
  after the first review, approvals invalidated, 10% discount requested, four distinct
  stakeholders approve, PDF/DOCX generated and CPQ simulator reconciles exactly.
  The PDF had 34 pages; export content was checked programmatically.
- **RFP:** stored DOCX upload, durable extraction, analysis, reviewer decisions and
  release gates. Model extraction is a deterministic fixture for this acceptance.
- **ServiceNow:** two-page snapshot, process interruption between pages, continuation,
  confirmed customer mapping, inventory preview/apply and existing-state baseline.
- **Salesforce:** completed Account snapshot, explicit adoption, immutable provenance,
  duplicate prevention and cross-tenant denial.

The complete backend/API path uses real application logic and transactions, with
fixture identity and external transports. It is not an authenticated end-to-end
walkthrough of the deployed NTT environment. Temporal dispatch is simulated; an
actual Temporal worker integration test is still part of deployment acceptance.

## Failure and integrity checks

- Lost CPQ acknowledgement after the simulator committed a quote: the next worker
  reused the idempotency key and produced one quote.
- Connector endpoint changed during that uncertain write: retry stayed pinned to
  the original connection revision.
- Partial stakeholder approval did not cancel dispatch for the original review cycle.
- Carried-forward approvals did not duplicate immutable review decisions.
- Expired worker claims could not complete another worker's job or publish a sync page.
- Successful paginated progress did not exhaust the consecutive-failure budget.
- RFP recovery waited for the prior analysis lease instead of consuming all retries.
- Connection changes, foreign-origin pagination, missing units, duplicate records,
  stale revisions, revoked access and immutable-row edits were rejected.
- Upgrade recovery retained the original actor and did not recreate existing jobs.

## Browser checks

Chrome exercised the actual Operations, saved-inventory and customer components
against isolated API fixtures: readiness checks, authorised retry, snapshot selection,
preview/apply with the current revision, opening the updated opportunity, and CRM
account adoption. All passed without browser errors. Screens were inspected visually.
This proves the new component interactions, not live SSO or deployed API routing.

## Backup and restore

A custom-format `pg_dump` of the disposable acceptance database was restored with
`pg_restore --exit-on-error` into a second database. Every NTT table's row count and
ordered row-content fingerprint matched. Forced row-level-security, trigger and
validated foreign-key counts also matched: 335 NTT tables, 328 forced-RLS tables, 274 application triggers and 426 validated foreign keys across the retained synthetic schemas. This is a local schema/data recovery
check; it does not establish the deployed backup schedule, encryption, RTO or RPO.

## Bounded performance

Four concurrent reads of the approved 150-VM, primary-plus-DR proposal completed
in approximately **2.5–3.8 seconds** across local runs. Each read returned all 150
source workloads and a reconciled release. Runs shared Docker resources with other
local applications. This is neither a production throughput benchmark nor an SLA.
Approved-rate validation caching is separately regression-tested for reuse and
invalidation when the configured file changes.

## Before NTT commercial use

Deploy the migration and separate worker in a controlled environment. Confirm real
individual identities and OIDC revocation, approved catalog/terms, actual ServiceNow
and Salesforce scope, Oracle CPQ idempotency/readback, billing and capacity contracts.
Agree retention and performance targets, qualify deployed restoration, and complete
independent security testing. The read-only readiness report deliberately separates
configuration checks from this live acceptance.

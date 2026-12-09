# Production data and integration architecture

The model proposes. Server code validates, calculates and releases. The editing
aggregate remains the saved solution JSON; immutable relational records are derived
in the same transaction. There is no independently editable second copy of a deal.

## Domain model, version 2

| Domain | Persistent records | Integrity boundary |
|---|---|---|
| Customers | Accounts, account events, external identities | Tenant/workspace keys, optimistic revisions; explicit CRM/CMDB mapping |
| Design | Revisions, resources, relationships | Immutable revisions; both edge endpoints belong to the same revision |
| Source estate | Hosts, datastores, licences, workloads, network and storage memberships | Source quantities/provenance retained; VMware remains source-only |
| Requirements | Facts, answers, evidence per revision | Exact revision binding; unknown evidence is not a pass |
| Catalog and pricing | Catalog versions/products, calculations, BoM lines | Content digests, registered product/unit identities, original rate snapshot |
| Reviews | Assigned tasks, immutable decisions | Revision and applicable-policy binding; actor and ownership retained |
| Release | Release snapshots, quote lines, CPQ outbox | Immutable approved content; reconciliation controls quote-ready |
| Integration work | Jobs, job events, heartbeats, sync runs/pages/records | Transactional enqueue, leases, fenced commits, bounded retries |

All added tenant data has forced row-level security and composite ownership keys.
Foreign keys reject orphaned resources, workload memberships and quote lines.
Immutable records reject updates and deletes. Numeric quantities reject non-finite
values. Monetary lines retain the server calculation and released currency.

```mermaid
flowchart LR
  Customer --> Deal
  Deal --> Revision
  Revision --> Workloads
  Revision --> Graph
  Revision --> Requirements
  CatalogVersion --> Calculation
  Revision --> Calculation
  Calculation --> BoMLines
  Revision --> ReviewTasks
  ReviewTasks --> Decisions
  Decisions --> Release
  Release --> QuoteLines
  Release --> Outbox
  Outbox --> DurableJob
  DurableJob --> ReconciledQuote
```

Migration backfills current saved designs and available immutable revisions. It
copies historical released quote lines from their original snapshots. It does
**not** invent missing historical draft prices or reconstruct incomplete old events.
Current draft calculations use the configured catalog at migration time. Existing
proposal snapshots and source evidence remain unchanged.

## Durable execution

Run the worker as a separate process using a provisioned, scoped identity and the
same application/database configuration as the API:

```sh
PYTHONPATH=server python scripts/run_ntt_worker.py --user PROVISIONED_USER_ID --org ORGANISATION_ID
```

The API commits the request and job together. Workers claim with `SKIP LOCKED`, use
120-second leases renewed every 30 seconds, and commit only while owning the claim.
Transient failures retry with bounded backoff; five consecutive failed attempts
become visible dead letters. Successful page/batch progress resets the consecutive
failure budget. An expired RFP analysis lease is respected before recovery. No
external HTTP request holds a connector paging transaction open.

Jobs cover context extraction, RFP parsing and delegated analysis, connector sync,
review workflow dispatch, and CPQ delivery. The existing Temporal review workflow
remains in use; the queue makes dispatch durable. PDF/OCR stays in the context
handler. Extraction does not publish context or approve RFP findings.

Operations displays owners, status, retries and recovery guidance. Retrying retains
the original actor and operation key; current authority is rechecked. It does not
transfer permissions to the operator clicking Retry. Dead letters are not silently
restarted. For pre-queue upgrades, an integration owner can run:

```sh
PYTHONPATH=server python scripts/run_ntt_worker.py --user PROVISIONED_USER_ID --org ORGANISATION_ID --recover-pending --once
```

This adopts unfinished context, RFP and CPQ requests under their original,
still-provisioned actors. Existing jobs are untouched. The command reports records
whose former actor needs re-provisioning. Stop old in-process workers before this
upgrade recovery; do not run two application versions against unfinished requests.

## Connector behavior

| Connector | Implemented boundary | NTT acceptance input |
|---|---|---|
| ServiceNow | Paginated, durable snapshots; explicit customer and CPU/RAM/disk-unit mapping; preview/apply generic workloads and a MACD baseline | Instance scope, fields, units and customer IDs; relationships beyond the VM inventory contract need a separately approved mapping |
| Salesforce | Paginated snapshots; explicit Account adoption with immutable provenance and idempotent customer identity | Approved Account query and fields; existing-account matching must be confirmed, never inferred |
| Catalog API | Typed, versioned product snapshots; duplicate/unit/currency/floor checks | Approved product mapping and Finance rate publication; synced prices do not auto-approve themselves |
| Oracle CPQ | Post-release write, stable idempotency key, destination-version pin, stored line IDs and exact readback reconciliation | Actual Oracle commerce field contract and live write/read acceptance |
| Billing | Read-only subscriptions/commitments/expiry, recurring delta and day-based proration | Customer and subscription read contract; no invoice writes |
| Capacity | Configured bounded read adapter | NTT capacity business schema and provisioning/reservation contract; no resource reservation is claimed |

Completed snapshots are visible only after all pages commit. Paging is bounded to
10,000 records/100 pages and stays on the configured HTTPS origin. Changed connector
configuration invalidates an unfinished sync. CPQ retries retain their originally
pinned destination; editing a connection cannot redirect an uncertain quote write.
A mismatch, stale release or expired quote never becomes quote-ready.

## Rules, validation and commercial controls

Production requires expected-outcome tests for a rule draft and independent
publication. Applicable policy content, evaluator version, solution and selected
prices bind a review. Unrelated policy publication does not invalidate a review;
changed applicable policy does. Validation groups outstanding decisions by owner
and gives a remedy and release stage. Critical unknowns remain blocked.

`NTT_OPERATING_MODE=production` is operator-controlled. It rejects demo-admin
impersonation and unapproved/expired commercial inputs. Provision enterprise OIDC
issuer/subject identities and a confirmed group policy. Client role selection cannot
grant membership. Trusted worker access is separately provisioned and rechecked.

Mount `NTT_APPROVED_PRICEBOOK_FILE` read-only. It identifies the DPC base pricebook,
version, USD currency, attributable approval/validity dates and registered SKU/unit
rates with price, floor, cost and billing basis. Uncovered products remain estimates.
Validated rates are cached by file modification identity, then invalidated on change;
release still checks current validity and approval binding. Hyperscaler planning
rates are not turned into NTT-approved commercial rates by this file.

## Deployment and operations

1. Back up the NTT database and qualify restoration to a separate database.
2. Install the overlay into the qualified host; do not overwrite unrelated apps.
3. Stop old API/background workers for the schema transition. Run
   `PYTHONPATH=server python scripts/migrate_ntt_domain.py` with the migration/admin
   identity. The additive migration is transactional and rejects invalid graphs.
   On the hosted AgentFabric stack, also run its explicit release migration
   (`python -m utils.db.migrate --runtime-password-file PRIVATE_PASSWORD_FILE`)
   with the maintenance identity. This verifies restricted runtime privileges and
   stamps the host schema revision; a domain-only migration is insufficient.
4. Provision individual members, the worker identity, OIDC and commercial inputs.
   `scripts/provision_ntt_worker.py --owner WORKSPACE_ADMIN_ID --org ORGANISATION_ID`
   creates a non-interactive, workspace-scoped operations principal. Run it with
   the maintenance identity and keep the returned IDs in the private worker
   configuration. It does not grant organization administration or model access.
5. Start the API and durable worker with identical mode/catalog configuration.
6. Recover pre-queue pending work if applicable; inspect Operations.
7. Run `PYTHONPATH=server python scripts/check_ntt_readiness.py --user USER --org ORG`.
8. Complete NTT acceptance before enabling commercial release for real customers.

The readiness command is read-only and exits nonzero for failed integrity,
heartbeat, overdue/dead work, identity, approved-rate or connector configuration
checks. It reports configuration readiness separately from production qualification.
A green configuration check is not proof of live integration acceptance.

Keep database backups encrypted and access-controlled, including uploaded documents,
source inventories and quote snapshots. Set retention and restore objectives with
NTT; immutable commercial records must not be deleted by ad-hoc cleanup. Worker
jobs and staged snapshots need a tenant-approved retention policy. Roll application
code back with the additive tables retained; never delete the ledger to bypass a
migration or integrity failure.

## Qualification boundaries

See [qualification results](qualification-2026-12-09.md) for the current local evidence.
The suite uses isolated PostgreSQL, provisioned fixture identities and simulated
external transports. It exercises real calculators, rules, database transactions,
review transitions, release, export and reconciliation code. It does not certify
live NTT SSO, commercial rates, Oracle mapping, provider/OCR availability or an
internet-facing deployment. NTT must also approve retention, operational RTO/RPO,
agreed load objectives and independent security acceptance.

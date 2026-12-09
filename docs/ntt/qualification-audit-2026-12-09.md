# Studio UI, AI audit and workflow qualification — 9 December 2026

## Delivered changes

- Consistent panel, card, metric, table and control spacing; responsive desktop,
  tablet and narrow-screen layouts. Tools is labelled **Design tools**.
- **AI Audit** navigation for provisioned architects and workspace administrators.
  It exposes real agent/model calls, redacted requests, supplied context, output
  schemas, responses, timing, usage basis and token counters. Old missing receipts
  are labelled, never reconstructed. Provider private reasoning is excluded.
- Revision-bound advisory architecture review using the existing agent harness.
  Every node and relationship is retained in a compact graph representation;
  included billing and node sizing notes are explicit. The 383-node/3,994-edge
  estate fits the bounded model context without dropping graph relationships.
- Finance can request Business Head acceptance of the exact discounted price.
  Decisions bind design, rules and pricing; Finance approval remains necessary.
  Unpriced lines and arithmetic failures cannot be waived.
- Explicit conversational VM counts, guest OS, RPO/RTO and named primary/recovery
  sites survive compilation. Homogeneous chat OS declarations drive licensing
  without creating fictitious RVTools records. Mixed/partial OS input stays unknown.
- DPC application DR defaults to full-capacity warm standby. Standard infrastructure
  remains HA. Explicit exclusions and manually sized recovery allocations survive.
  Chat storage includes a labelled 15% journal allowance, rounded to TB.
- Backup restore-point objectives and cross-site replication RPO are evaluated
  separately. Explicit “no databases” and private application exposure no longer
  trigger unrelated requirements. Recovery graphs require a recovery location.
- Late role/opportunity reads cannot pull the user back after navigation. Pending
  opportunity loads disable competing selection controls.

Rule evaluator version is `ntt-rules-2.5`; changed evaluation binds fresh approvals.
Existing released snapshots are not rewritten.

## Automated verification

- Backend suite: **1,259 passed, 16 skipped**. Opt-in checks are reported separately.
- Frontend suite on the integrated host tree: **176 passed**.
- Committed isolated-database workflow/audit qualification: **12 passed**.
- Follow-up reviewer and migration checks: **41 passed, 1 opt-in skipped**.
- Production frontend build performs TypeScript checking; integration manifest
  includes 381 payload files with verified hashes.

| Requested journey | Evidence |
| --- | --- |
| Design Together, DC and DR | Actual hosted model brief analysis, propose/apply, 12 primary + 12 recovery VMs, explicit RHEL 9 subscriptions, priced design and live submission to named reviewer queues. Separate isolated journey completes independent reviews and proposal. |
| VMware migration, DC and DR | 150-VM workbook; no overlap/double counting; DC architect approval then DR addition resets reviews; 150 recovery workloads; preserved source evidence and matched quote totals. |
| Product exception | An unpriced custom registry request blocks pricing and routes to Product. Product maps it to an existing approved registry SKU; graph relationship and commercials reconcile. This does **not** prove self-service creation/publication of an entirely new catalog SKU. |
| Business Head price acceptance | Sales requests 10%; Finance escalates; four independent role actors plus Business Head approve the revision. Unauthorized self-escalation and preapproval release are rejected. |
| RFP | Actual hosted synthetic DOCX with DC/DR, commercial and legal clauses; three specialist agents complete 29 clauses; follow-up advice cites the source. The agents are not human bid/legal approval. |
| Architecture edit | Live browser adds an image registry and its relationship; Apply saves and navigates to BoM. Monthly price increases $95 after the existing 5% discount; proposal matches. |
| Cost Explorer | Isolated saved scenario adds $100/month, changing three-year benefit by $3,600 without repricing the deal. Live UI independently adds $1,200/year and shows the same $3,600 difference; baseline restored. |
| Design tools | All six tabs opened in the deployed browser: SKU templates (Kafka filtering), Catalog coverage, Prices & discounts, Design checks (owner filtering), Current & proposed (correct no-baseline state), Activity. CMDB/change calculations also covered by backend tests. |
| Assistant | Actual hosted answer has a harness receipt and sources; saved design and prices remain unchanged. |
| Exports/release | PDF and Word artifacts parsed and reconciled to commercials in isolated tests; live PDF download requested. Release/writeback uses a local CPQ simulator with readback, never a real customer send. |
| Access/audit | Actual restricted ledger, role denial, cursor pagination, missing-call denial, failed-call receipts, redaction and revision conflicts tested. |

## Live UI and operational checks

The browser verified AI Audit run/call details, named review owners, Architect and
Finance actions, proposal totals and Cost Explorer. Layout was checked at 1280,
768 and 390 pixels; no page-level horizontal overflow was present. Normal viewport
was restored.

The corrected live 12-VM design has no blocking design checks and submits to
Architect, Product, Delivery and Finance. It retains owned proposal conditions;
these are delivery/commercial obligations, not fabricated evidence of deployment.
Saved revision reads and saves for that case took approximately 0.5–1.1 seconds.
The 150-VM detail read took 4.8 seconds. These are observations, not concurrent-user
capacity or latency guarantees.

Real architecture judge calls completed for both estates. Model findings are
**advisory and can be wrong**: a review initially misclassified intentional DR
journal reserve as a quantity defect. Sizing notes and included billing are now
provided explicitly. Vendor capability, achievable RPO/RTO, network redundancy
and recovery-test evidence still require architect/delivery review. A model result
never grants approval or overwrites deterministic calculations.

Studio API readiness and the operations-worker heartbeat were verified. Monitoring
correctly reports one historical failed CPQ delivery: the saved outbox says
`not_configured` and there is no Oracle CPQ connection. NTT must confirm the field
mapping/idempotency contract and supply an approved endpoint/credential before
that delivery can be retried. It was not retried or hidden during qualification.

CareerCalling API, web, database and nginx container IDs and start times were
unchanged. Shared Studio database, Redis, Vault and workflow infrastructure were
not recreated by this feature rollout.

## Remaining scope and production inputs

- The workspace remains in planning mode. Rates and source licensing comparisons
  are disclosed estimates, not approved NTT offers or guaranteed savings.
- Brand-new commercial SKU registration/publication is not a self-service Product
  workflow; tested exception resolution maps to an existing registered product.
- NTT must supply identity/group mappings, approved catalog rates/floors and
  entitlements, delegation thresholds, service/contract schedules, and in-scope
  CPQ/CMDB/billing contracts and credentials.
- Actual CPQ delivery, enterprise SSO, off-VM recovery, alert delivery, independent
  penetration testing and agreed concurrency/load acceptance require the target
  production environment and responsible NTT owners.
- Physical microphone capture was not retested in this qualification.
- Controlled learning is proposed in [AI audit and controlled improvement](ai-audit.md):
  approved reusable cases, correction/outcome measurement, held-out evaluation and
  reviewed versioned publication. Automatic model training was not implemented.

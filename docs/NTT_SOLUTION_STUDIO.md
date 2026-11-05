# NTT DATA Solution Studio

Application: `/ntt`. Platform application directory: `/platform/applications`.
Workspace key: `ntt-solutions`. Existing operations routes are retained.

Current migration and DPC behavior: [implementation and validation boundaries](ntt/migration-implementation.md). The dated implementation notes below preserve the earlier milestones.

## Initial working implementation

- Shared and dedicated opportunity templates; 36 infrastructure, software and service catalog entries.
- React Flow architecture canvas with component selection, catalog configuration, quantity, zone and rationale editing; node positioning, connection creation/edit/removal and component removal.
- A single versioned solution feeds the canvas, BoM, commercial calculations and Mermaid export. CSV and printable proposals are available.
- PostgreSQL persistence with organization RLS, workspace membership, explicit application roles, optimistic revision checks and atomic append-only decision history.
- Sales, architect, product, finance, delivery and customer views. The workspace creator receives the requested internal `demo-admin` assignment, displayed as Workspace Administrator. Working-role changes do not impersonate another actor in the audit.
- Architecture gates for missing discovery answers, tenancy mismatch, missing protection, missing DR compute and unresolved noncatalog items.
- Quantity-aware recurring/one-time prices, term totals, floor checks and finance routing above the configured discount allowance. Saving a revised solution invalidates its approvals.
- Temporal `NttDealReview` waits for persisted review outcomes; the database owns business decisions. This initial workflow does not send reminders or execute orders. Failed initial dispatch is returned as `dispatch_pending`; automatic outbox recovery remains future work.
- Research uses the configured SearXNG service. Queries and source summaries are saved as opportunity events. A zero-result search is explicitly reported.
- Assistant requests use AgentFabric’s shared OpenRouter provider and server-configured MAIN_MODEL, after workspace membership and internal-role authorization. No canned model response or fallback impersonates a configured model. Similar approved opportunities are available in the assistant panel.

## Data provenance and boundaries

The included customer accounts, service identifiers, prices, floor values and 10% delegated discount threshold are curated reference data, not NTT-authorized commercial data. The catalog is not NTT's master product list. External CRM, CPQ, capacity and licensing systems are not connected. The internal simulator provides these commercial records.

GPU budgetary profiles now name H100 80 GB explicitly. Actual hardware availability, entitlements, region eligibility, sizing and service commitments require NTT-approved data. Current validation does not prove workload performance or full license compliance. Uploaded Excel parsing, full platform-specific architecture synthesis, product onboarding, learned-case curation, customer-specific record assignment and advanced pricing policies remain to be implemented.

The broad walkthrough administrator is deliberately distinct from production separation of duties. Production rollout must remove that assignment and provision named users. User-to-role assignment currently uses `ntt_members` in addition to AgentFabric workspace membership. Customer role use is limited to the administrator walkthrough until account-level access is implemented.

## Enterprise SSO

OIDC is optional and disabled when `ENTERPRISE_OIDC_ISSUER` is unset. Set an HTTPS issuer, `ENTERPRISE_OIDC_CLIENT_ID`, `ENTERPRISE_OIDC_CLIENT_SECRET` and `ENTERPRISE_OIDC_IDENTITIES` through the deployment secret/configuration mechanism. The sign-in page shows enterprise sign-in only when the provider is configured.

The identity map binds exact `issuer|subject` keys to existing `{userId, orgId}` records. Provider-supplied roles and email addresses never grant application authority. Sign-in fails if the local identity cannot be resolved or belongs to another organization. Roles are read from the existing backend. NTT tenant federation is not configured or verified. SAML and directory-group provisioning are not included in this iteration.

## Verification

- Production Next.js build, including TypeScript validation.
- `PYTHONPATH=server pytest server/tests/ntt/test_domain.py` for pricing, quantity limits, graph validity, custom items and Mermaid escaping.
- With the existing PostgreSQL test environment, `PLATFORM_DB_TEST=1 PYTHONPATH=server pytest server/tests/ntt/test_database.py`. This test creates a temporary schema/role and rolls back; it verifies RLS, roles, stale revisions, full review completion, approval invalidation and rollback on audit failure.
- `node --test client/tests/ntt/sso.cjs` verifies disabled/default OIDC, exact subject provisioning and rejection of incorrect organization bindings.
- Browser verified: canvas quantity edit changed live totals, save created a durable revision, 15% discount generated Architect/Delivery/Finance tasks, persona queues exposed the right review, and all three recorded decisions completed the quote approval chain.
- Temporal confirmed the corresponding `NttDealReview` execution completed.

A real OpenRouter response was verified in the browser using the existing credential and configured openai/gpt-5.2 model. It identified the three-primary versus two-recovery VM sizing gap and asked for scope and dependency confirmation; the response is persisted with its solution revision. A public research test reached SearXNG but returned no sources; successful retrieval has not been established.


## Rules, knowledge and conversational design (2026-10-02)

The user-supplied `NTT_DATA_AI_Cloud_BoM_Business_Rules.pdf` is an implementation baseline, not NTT-approved commercial evidence. All 42 B/C/S/N/P/Q rules were imported with their original questions, rationale and page references into `rules_seed.json`. M01/M02 add explicit operating scope and coverage, and F01 governs Finance routing. The workspace publishes immutable rulebook versions with actor/time under organization RLS. The source text is governed rule knowledge used directly by the assistant; this is not a claim that the PDF was indexed into an external enterprise vector store.

Architects manage technical rules, Product manages catalog dependency/unit rules, Finance manages F01, and the requested workspace administrator can exercise those roles. No arbitrary expressions or executable scripts are accepted. New rules use bounded evaluator types, scope, known input keys, thresholds, severity, question, rationale and source/version. Finance routing cannot be disabled or scoped away. Below-floor prices always require Finance through F01.

Deterministic evaluators cover replication bandwidth, an explicitly indicative incremental-forever backup estimate, restore time, surviving dedicated-host capacity, per-zone managed OS coverage, purchasable units, catalog pricing, required facts, numeric thresholds and required SKUs. Vendor compatibility and operational claims use named technical attestations, not LLM judgments. Unknown/violated blocking rules prevent technical approval. Engineering calculations that fit their inputs remain unknown until an architect or delivery reviewer attests to those input sources; mathematical sufficiency is not source validation. A saved solution clears its technical evidence and approvals. Rule publication invalidates existing in-review/approved deals. Evidence is bound to a rule signature and the solution; changing a rule makes its old evidence inapplicable.

The backup estimator assumes equal policy per copy and no periodic fulls; product-specific retention, legal-hold reclamation, deduplication and per-copy schedules need dedicated adapters. Reduction above 1 remains unknown; the current default is no reduction. The host calculator verifies aggregate surviving resources, while individual VM/NUMA placement remains a separate review. Measured throughput and available allocation are explicit inputs, not inferred from nominal NIC speed. These calculations do not independently prove source measurements or actual site capacity.

`Design together` asks focused questions and displays captured requirements alongside the conversation. OpenRouter returns a schema-checked proposal of known facts, requirement updates and catalog components. Applying a proposal requires its stored event ID and exact current revision; stale/replayed proposals fail. The model cannot change price floors, approve rules, or bypass role checks. Prices are never supplied by the model. Existing SKU/zone quantities are replaced, not incremented; new components remain subject to connection/design review on the canvas. Conversation history and proposals persist in the audit stream.

## Budgetary pricing and Managed Services

The 2026-10-02 INR pricebook uses planning assumptions, not NTT list prices or proven supplier costs. Public E2E pricing was checked on 2026-10-02 for a sanity benchmark: https://www.e2enetworks.com/pricing . The page lists H100 at USD 2.69/GPU-hour and 1 TB block storage at USD 100/month, excluding taxes. CPU profiles differ, so their figures are not direct NTT equivalents. Enterprise operations, licensing, connectivity scope and commitments need separate validation. Floors are internal planning guardrails, not actual NTT margin data.

Representative monthly list rates: 4-vCPU/16-GB VM INR 8,000; H100 80-GB node INR 195,000; 1-TB performance block storage INR 9,500; managed OS business-hours INR 3,500/instance; managed OS 24x7 INR 6,000/instance; platform operations INR 45,000/cluster; network operations INR 4,500/device; service management INR 15,000/service. A recovery exercise is INR 45,000 one time. PostgreSQL and firewall operations stay in their own bundles. OS management includes primary and recovery compute, excludes application operations, and does not promise a contractual response-time SLA.

Existing solutions retain the 2026-10-01 rates until explicit repricing. Applying a conversational change that adopts the current pricebook shows before/after recurring totals. Every reprice creates a new revision and invalidates approvals. Catalog APIs return the selected pricebook; clients cannot silently change it through ordinary saves.

NTT dependencies remain the authoritative service/price catalog and commercial floors, CRM/CPQ customer contracts, capacity/service-eligibility inventory, vendor licensing/compatibility sources, ITSM operating scopes, identity federation and procurement/order systems. Public research remains supplementary opportunity context, not approval evidence by itself.


Verified in the running UI: policy baseline published as version 1 and reset the old approved quote; a conversation proposed three primary and two recovery managed-OS instances without duplicate database/firewall operations; explicit application repriced the opportunity to INR 119,000/month at its requested discount; a second conversation captured planning-only DR inputs and the engine independently calculated 1.0 Gb/s required versus 0.5 Gb/s allocated. Technical findings remain open. These are synthetic opportunity records, not customer commitments.

Latest regression run: 19 backend tests passed, covering immutable rule publishing, Finance ownership restrictions, missing-evidence approval rejection, stale rule versions and proposal replay, RLS, audit rollback, pricing revisions, sizing arithmetic and per-zone managed coverage. Production Next.js build and TypeScript validation passed.

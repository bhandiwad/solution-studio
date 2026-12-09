# NTT Solution Studio working agreements

Decision baseline: 5 November 2026. Scope: this application and engagement only.
This records accepted user direction, not proof that all requirements are implemented or production-validated. Later explicit changes supersede it; update affected decisions/tests. Earlier design documents may contain superseded instructions.

- Customer access is bound to a server-provisioned `ntt_members.customer_id`; unbound customer users fail closed. Workspace membership alone does not grant access to every account. Demo-admin persona previews remain workspace-scoped. Customer catalogs omit monthly/annual price floors and internal floor policy.
- Chat reads retain the latest actionable proposal, not every full preview on the same revision. Audit events remain immutable in storage. Context processing has bounded capacity; delayed attempts cannot overwrite a newer retry. Split RFP extraction retains context citations and agent contributions.

## Product and authority

- Extend the existing AgentFabric workspace and dedicated Solution Studio UI. Reuse platform identity, providers, secrets and integrations. Do not rewrite or add orchestration just to demonstrate agents.
- AI interprets, proposes and explains. Server code calculates, prices, validates, draws from the graph and releases. Apply proposals against their stored event/revision. Neither client nor model sets authority, approvals or prices.
- RFP Analyst document intake and reviewed handover are in scope. The older mock-only/upload exclusion is superseded. Preserve clause provenance; bid, compliance and legal/commercial acceptance remain reviewed decisions.
- Chat/voice, templates and RVTools converge in Design Together. Import is not limited to opportunity creation; chat stays available afterward. Migration intent in chat should expose assessment.

## Context and agent execution

- Organisation, customer and deal documents share one context handler. PDF/OCR, Word, Excel, CSV and text parsing belong there, outside the agent harness. Publishing a document makes it reference evidence, never a catalog price, executable policy or approval.
- Context is versioned and permission scoped. Deal proposals retain the references used; publishing/replacing/removing a source requires regeneration of a stale proposal before apply. Existing saved scope is not silently overwritten.
- The reference library includes explicitly labelled planning profiles, not assertions of approved NTT policy or customer contracts. Customer context for a new RFP is selected explicitly and remains attached through handover; never infer that scope from an untrusted document name. Brief analysis retrieves against the brief, not the button's generic prompt.
- Agents & sources displays actual completed harness outputs, timings and validated reference excerpts. A context observation is model analysis, not an executable rule, customer confirmation or human approval. Do not fabricate agent participation for older assessments without receipts.
- All NTT generative model paths use the shared agent harness. The authenticated domain adapter binds workspace, actor, subject and revision; calculators, rule checks, diagrams and approvals remain deterministic services.
- RFP analysis delegates sequentially to technical/serviceability, commercial/eligibility and legal/delivery specialists. The server consolidates validated source-grounded results. These are analysis results, not stakeholder sign-off. Analysis runs in bounded background batches with saved progress and a resumable lease; the browser polls rather than holds a model request.
- Architecture compilation preserves explicit relationships and manual positions. Application groups define data-service relationships; source VLAN membership is not an application dependency. Ambiguous multi-service connections are warnings requiring explicit mapping.
- Rule draft tests preview affected active opportunities. Publishing invalidates reviews only for designs with changed applicable rules; unrelated approvals are retained. References and human review are not reported as automated passes.

## Accepted domain decisions

| Area | Current direction |
| --- | --- |
| Source/target | VMware may be source evidence/licensing, never a target runtime/SKU. NTT shared, dedicated and hybrid placement are in scope; AWS/Azure/GCP are additional mapped target paths. |
| DPC | Customer label: NTT Dedicated Private Cloud. OVE is the underlying platform; Kubernetes runs in OVE guest VMs. Do not casually rename internal identifiers. |
| Hardware | Generic host profile; the earlier prescribed R760 model is superseded. Capacity assumptions remain labelled until replaced by catalog data. Keep physical cores, threads, sockets and vCPU distinct. |
| Source truth | Preserve reported RVTools quantities with provenance/units. Do not replace cores with CPU-model guesses or apply one workbook's 672-thread correction to another. Surface actual ambiguity separately. |
| Missing VM size | Use the agreed 4 vCPU / 16 GiB conversational planning choice, visible/editable. Preserve explicit sizes and imported per-VM allocations. |
| Scope | Preserve quantities, exclusions, named products and recovery intent. VMs/storage/backup do not imply PostgreSQL or another application service. |
| Management | NTT-managed infrastructure/guest OS default for NTT cloud; RHEL 9 fully managed. Do not rewrite other guest OSs or infer license entitlement from managed operations. |
| Foundation | Separate management and backup zones; firewall/LB in HA. Respect explicit constraints and shared-service billing units. An HA label is not verified topology/SLA. |
| DPC products | Virtual Palo Alto and F5, internet, Pure Storage, Portworx, Rubrik and required management services enter architecture and BoM as applicable, without double charging bundles. |
| Recovery | If DR is requested, default application scope to all workloads, editable afterward. Clarify application recovery; derive standard DR infrastructure instead of repeatedly asking about internet/firewall/LB. Explicit no-DR remains no-DR until changed. |
| Guests | Assume standard supported releases under a maintained support policy; flag old/ambiguous releases. Do not repeatedly ask users to prove ordinary OS support or imply application certification. |
| Economics | Default benefit is platform-license comparison; other infrastructure is assumed equal and excluded from the difference. Full-TCO scenarios are separate. No forced positive savings or investment ROI/payback claims from license savings. |
| Legacy licenses | Preserve Enterprise Plus + vCenter as legacy evidence. Use separate VVF/VCF forward planning alternatives; no annualized acquisition cost or duplicate included products. Planning is not a guaranteed renewal offer. |
| Currency | Reference display defaults to USD unless specified. Retain native source currency and explicit FX. Estimates are not NTT-approved prices; never relabel EUR as USD. |

## UX and reviews

- Hide Switch Application in the Solution Studio header for now (16 November 2026). Keep the working-role selector and Studio navigation; this is a presentation change, not a permissions change.

- Concise professional UI: icons, primary actions and disclosures, without customer-facing demo/developer instructions.
- Real processing animation/status, Enter-to-send, contextual placeholders and hideable panels. Apply should visibly update state and navigate appropriately.
- Relevant choices replace static questionnaires. Resolved choices advance; input/history survive retries/reloads; errors identify a remedy rather than expose raw JSON.
- Diagrams show traffic flow, storage relationships, management, prod/nonprod/VLAN separation and actual DR workloads. Group large estates with drill-down; preserve underlying graph and inspect text/edge overlap.
- Categorized BoM and proposal reconcile to saved design. Catalog gaps retain an owner and justified alternatives, including VM-hosted services where applicable. Missing prices are not zero.
- Sales requests discounts; applicable Finance authority approves. Named reviewers see a specific action, state age and total proposal age. Provisioned walkthrough personas do not imply real SSO accounts.
- Preparation, submission, review, approval, release, CPQ reconciliation and sending differ. Revisions invalidate affected approvals; Business Head exceptions are scoped/audited.
- Walkthroughs permit disclosed defaults and noncritical warnings. Group residual decisions by owner; do not expose every policy as a user question or invent attestations. Preserve true quantity, arithmetic, price, authority and release constraints.
- PDF/Word proposals need readable scope, architecture, commercials, managed services and applicable SLA/terms. Do not invent contractual guarantees or claim official NTT standards without authority.

## Verification and sources

- Use exact briefs/workbooks and compare facts, architecture, BoM, review and exported output. See [regression-scenarios.md](regression-scenarios.md).
- Verify larger estates, edits/DR during review, roles and reload. Local CPQ fixtures and exported proposals do not prove a live integration or sent quote.
- Provider transcription and physical Chrome microphone capture are separate checks. Reuse configured credentials through the platform; do not copy secrets into guidance.
- External research is context, not catalog/contract/approval truth. Approved-case retrieval is not model training.
- Explicit chat VM counts include OS/version and workload qualifiers (for example, "12 RHEL 9 application VMs"). An OS version is never a VM count. Explicit RPO/RTO values override planning defaults.
- DPC DR defaults to full primary application/service capacity in warm standby, labelled as a planning assumption. Preserve explicit exclusions and manually sized recovery resources. Migration's selected-workload scope replaces preliminary intake DR capacity. Recovery feasibility still needs deterministic checks and Delivery validation.
- Explicit homogeneous guest OS declarations in chat drive guest subscriptions without inventing RVTools inventory. Mixed/partial OS declarations stay unresolved. Backup restore-point objectives are distinct from DR replication objectives; both are checked. Recovery storage includes an editable, labelled journal reserve, and any recovery graph requires a named recovery location.
- AI Audit records actual harness calls, usage basis and redacted request/response receipts. Historical missing payloads are not reconstructed. Model architecture reviews are advisory and revision-bound; they do not grant approval or change commercial calculations.
- Measure current load/chat/apply/review paths before a demo; prioritize stability and don't reuse historical timings/test counts as current evidence.
- Inspect `server/services/ntt/`, `client/src/app/ntt/` and their imports. Workflow: `docs/NTT_PROPOSAL_WORKFLOW.md`; integrations: `docs/ntt/v04-integration-contracts.md`; source history: `docs/ntt/rvtools-metadata-and-guest-support.md`, `source-licence-pricing.md`, `migration-implementation.md`.
- Treat older notes as inspection aids where this baseline supersedes their hardware, RFP, source-core or strict-review assumptions.

## Production foundation (9 December 2026)

- `NTT_OPERATING_MODE=production` is an operator setting, never a request parameter. It requires the domain migration and enterprise identity; demo-admin impersonation cannot enter this mode. Planning remains available for the existing workspace until NTT identity and commercial inputs are supplied.
- Published applicable rules, engine and prices bind approvals. A global rulebook version change without an applicable content change does not invalidate a v2 approval. Legacy releases retain their original immutable evidence.
- Monthly rounded BoM line totals are the payable schedule. Contract value is monthly subtotal times term plus setup. Annual reference rates are converted before line rounding. The changed pricing binding requires a fresh review; old released snapshots are not rewritten.
- The additive domain ledger captures immutable design revisions and relational resources/relationships. The editable JSON aggregate remains authoritative for edits; ledger records are derived transactionally, not independently editable. Current revisions are backfilled; incomplete historical events are not presented as complete reconstructed designs.
- Production rule publication requires expected outcomes for at least two different scenario outcomes (or confirmed absence in two retirement scenarios) and a publisher who did not author any revision of that draft.
- Connector schema previews are read-only and do not imply synchronisation, customer mapping, product approval or a live NTT integration.
- Domain migration v2 derives revision-scoped inventory, requirements, catalog/calculation, review and quote records transactionally. The solution JSON remains the sole editing aggregate; do not add a second editable copy or rewrite historical quotes at current prices.
- Context/RFP extraction, delegated analysis, sync, review dispatch and CPQ use the durable application worker when v2 is installed. Preserve original actor, operation key, destination revision and lease fencing on retries. Synced catalog data does not grant commercial approval.

- Domain v3 separates non-interactive operations grants from human business roles.
  Never assign service principals to architect/product/finance/delivery review queues.
  Every job retains its originating actor and rechecks authority before work and completion.
- `NTT_LAUNCH_SCOPE` is server-owned. Assessments do not require every connector;
  quote issuance, sync and billing require their own enabled scope in production.
  Outside-scope checks remain explicitly outside scope, never silently counted as passes.
- Operational health includes worker liveness, overdue work, lease loss and failed jobs
  with owners/remedies. Database or backup evidence failures must not produce green status.
  Keep monitoring on loopback and configure actual alert destinations before production.

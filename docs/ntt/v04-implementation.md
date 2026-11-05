# Solution Studio implementation 0.4

Implemented against the existing application. The model proposes a revision-bound change; the application owns validation, graph assembly, calculations, prices, identity, approvals and release.

## Runtime boundaries

| Area | Implemented behavior |
| --- | --- |
| Targets | OpenShift Virtualization, AWS, Azure and GCP. Historical opportunities remain readable. VMware products and target quotes cannot enter a new design, executable rule evaluation or export. Supplied source rows remain archival and visible as excluded from execution. |
| Host and placement | Generic dedicated host: two 32-core processors, 64 physical cores, 128 threads, one socket-pair, 1,024 GiB installed and 922 GiB assumed usable. Vendor, server model and processor model are unspecified. Conservative placement tests individual workloads on the surviving host pool. Production RAM overcommit is rejected. |
| Management | Stable server-owned graph nodes and typed edges cover production control plane, workers, infra or an owned waiver, load balancers, DNS, certificates, administration, observability, backup and conditional ODF. Recovery gets its own platform layer. Cloud graphs have explicit account/network/subnet boundaries and management services. |
| Evidence | Authenticated reviewers record ownership, RPO/RTO, certified guests, backup-version support and OpenShift entitlement. Records bind to the graph, placement inputs and target. Scope changes mark them stale; canvas moves do not. These records are attestations of cited evidence, not independent vendor certification. |
| Catalog mapping | Product mappings to generated components retain server-recorded provenance through recompilation. A target, region or catalog change invalidates the mapping. Logical cloud boundaries are excluded from commercial lines, not presented as free products. |
| Licensing | Physical-core and socket-pair plans feed the graph and BoM. Imported Windows/RHEL guest fields produce explicit planning quantities; Oracle records the full eligible physical-core domain without inventing a core factor or rights. Unknown commercial terms remain blocked. |
| RVTools | Allowlisted generic workload fields only. Preview is bound to tenant, opportunity and revision; Apply reads the stored preview, not client-supplied workloads. Unknown sizes remain unknown. Preview supports 10,000 workloads; Apply is atomic and limited to 150 per opportunity. |
| Post-import design | Import returns to Design Together with the inventory totals and contextual checkbox decisions alongside text and voice. Individual imported VM identities and allocations survive proposals; additional VMs and VM-hosted dependencies are additive. The server recalculates the total. Allocated disks become an explicitly assumed whole-TB storage plan, not measured demand. |
| Architecture views | A derived application overview and separate platform/management view retain original node and edge IDs. Groups expand to individual components; All components provides a searchable inventory. Fullscreen and readable zoom avoid fitting a large estate into a single vertical strip. Management settings and review evidence sit below the canvas. |
| Voice capture | Browser recordings finalize before tracks stop, are converted locally to mono 16-kHz PCM WAV, and are checked for silence/truncation. Microphone selection, input level, capture-state diagnostics and failed-recording playback distinguish capture problems from provider failures. Actual microphone capture remains browser/device dependent and is not established by a provider fixture test. |
| Cloud cost | A versioned, hashed snapshot includes 12 Linux VM configurations across the three providers' selected India regions. Quotes make no live pricing call. Public USD infrastructure cost, the 730-hour assumption and NTT selling prices are separate. Windows and unsupported services require Product mapping. |
| Drawing | Server graph to deterministic D2 and SVG using pinned open-source D2 0.9.0 with ELK. Offline fixed icon maps, graph lint and bounded rendering. Mermaid remains a text diff. An on-page SVG preview and downloads use the same saved graph. An export is not a release or a quote. |
| Identity | OIDC issuer/subject map only to provisioned actors. Confirmed group policy intersects provisioned roles; client role requests cannot grant authority. Verified identity expiry is capped at one hour. |
| Release | Required reviews bind solution, policy, pricing and tax content. Release recalculates gates and atomically saves an immutable snapshot plus CPQ outbox before any CPQ call. |
| CPQ | Confirmed adapter mapping, idempotency key, stored quote/line IDs, response version and exact readback reconciliation including GST. A partial acknowledgement, mismatch or stale binding cannot become quote-ready. |
| Billing | Read active subscriptions and commitments. Calculate ex-tax recurring delta and actual-day proration from the release. Unsupported commitment/expiry schedules stay blocked. There is no invoice write. |
| RFP | Prepared interactive assessments remain separate. No upload route, tender parser or deal creation from RFP scenarios. |

The current migration and DPC additions are described in [migration implementation](migration-implementation.md). They remove the named server model; the verification records below describe the earlier 0.4 run.

## Verification

- Backend: 293 passing NTT tests, including authenticated HTTP flows and rollback-only PostgreSQL tests with forced tenant isolation (9 October inventory follow-up).
- Frontend: 33 tests, production build and TypeScript validation passed; focused suites cover architecture grouping, all VM catalog families, checkbox selections and audio preparation.
- Actual D2 rendering: all four targets rendered to SVG with byte-identical repeatability for the same graph.
- Existing data: all 14 pre-change opportunity records remained readable without migration or mutation.
- Release/CPQ: a full graph with all five platform attestations passed release and exact CPQ reconciliation using a stub transport. Unpriced, stale, missing-evidence and mismatched responses were tested as blockers.
- Live assistant acceptance: a dedicated Mumbai brief with 10 Linux VMs, 1 TB storage, backup and no DR produced a valid proposal; Apply created revision 2, opened Architecture and retained all 10 VMs in the graph and BoM. Missing pricing and evidence remained explicit and release stayed disabled.
- Browser diagram check: server SVG preview rendered and the authenticated SVG download completed as `solution-architecture.svg`; the downloaded file parsed as SVG with application, R760 and control-plane labels.
- Browser inventory check: an RVTools workbook preview retained two workloads and their CPU/RAM/disk totals while dropping source licensing and pricing columns.
- Actual supplied workbook: `RVTools_export_sample.xlsx` was independently summed, parsed and uploaded through the browser. Preview and Apply retained 42 VMs, 170 vCPU, 420 GiB RAM and 15,164 GiB allocated disks, including three powered-off workloads. BoM inspection confirmed 42 individual VM lines, 17 TB of assumed storage planning scope and 42 managed OS units. Catalog pricing remains incomplete.
- Actual platform view: the imported estate displays three control-plane nodes, three infrastructure nodes and four assumed R760 workers, plus API/ingress load balancers, DNS/certificates, bastion, monitoring/logging, backup and entitlement groups. Imported group drill-down retained all 42 named records.
- Browser conversation after import: selecting Keep all 42, Protect all workloads and No DR, then pressing Enter, produced a live OpenRouter proposal. Apply opened architecture at revision 3, retained all 42 VM allocations and added backup licensing, a one-copy repository planning baseline and backup operations. Retention/change-rate/copy-policy inputs remain unresolved. A text-limit failure found during this test was repaired with schema-aligned bounds and safe field-specific diagnostics before the successful retry.
- Review preparation: the same browser opportunity reached revision 4 after rebuilding/saving the graph. Submit for review displayed explicit planning defaults and unresolved dependencies/prices. Selecting a dependency opened the architecture action area. No defaults were accepted and no quote was released during this run.
- Dependency regeneration: each server compilation refreshes generated application edges. Platform API/ingress load balancers are not mistaken for application ingress, managed OS dependencies are explicit, and backup repositories receive backup edges rather than live application-volume edges. Manual graph connections are retained.
- Live voice provider: a known 5.9-second speech recording transcribed successfully twice through the existing Sarvam credential, including the new client WAV encoder and server validation. The user subsequently reported a flat meter in Chrome; audio-engine/device diagnostics were improved, but a fresh physical microphone test is still pending. No microphone audio was recorded by the test agent.
- Live local deployment: release, outbox and integration-event tables were initialized with row-level security enabled and forced.

These checks do not establish a live NTT identity-provider login, Oracle CPQ acceptance or billing integration. Those require the customer-owned contracts and endpoints below.

## NTT confirmations and configuration

NTT must confirm the generic host build, including RAM, disks and NICs; OpenShift edition and entitlement; approved unit prices and floors; and guest/backup support evidence. The supplied 1,024 GiB host remains a labelled assumption. The provided SKU source contains no selling prices; it is not replaced with invented prices.

The SSO issuer/client registration, provisioned identity mappings, group-to-role policy, Oracle Commerce field mapping and idempotency behavior, and billing read/proration contract are configuration prerequisites. Secrets use the existing secret backend; unsealing Vault remains an operations task.

See [integration contracts](v04-integration-contracts.md) for the confirmed adapter shapes and [cloud pricing provenance](cloud-price-snapshot.md) for snapshot coverage and source evidence. The Oracle connector supports the documented adapter contract; an NTT deployment with nested Commerce payloads needs an adapter exposing that contract.

## Main code paths

`design.py` compiles the target graph. `hosts.py`, `placement.py`, `management.py` and `licensing.py` provide physical calculations and stencils. `intake.py` handles workbooks; `cloud_price.py` loads pinned costs. `diagram.py` lints and renders. `identity.py` enforces enterprise identity. `pricing.py` computes GST, `release.py` persists release snapshots, `cpq.py` reconciles external quotes, and `billing_delta.py` computes read-only changes.

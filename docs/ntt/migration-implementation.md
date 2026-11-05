# Migration assessment and NTT dedicated private cloud

Updated 15 October 2026. Extends the existing Solution Studio and AgentFabric workspace.

## Journey

Choose **Migrate from VMware**, then import RVTools or describe the estate in Design Together. Confirm the source physical-core evidence, scope, consolidation and recovery choices. The server calculates an assessment. **Use this design** applies its saved candidate and opens Architecture, followed by BoM, review and controlled proposal release. Chat remains available after import.

Source estates can originate on premises, in another private cloud or on a hyperscaler. The dedicated VMware migration assessment currently handles RVTools and manually described VMware baselines. Targets are NTT dedicated private cloud, NTT shared cloud, AWS, Azure and GCP. VMware is a source licensing baseline, never a target SKU or runtime platform. RFP scenarios remain separate from live opportunities.

## Target and quantities

- The host is generic: two 32-core processors, 64 physical cores and 128 threads. No hardware vendor, server model or processor model is prescribed. Memory is an explicit planning assumption: 1,024 GiB installed and 922 GiB allocatable after a 10% reserve. NTT must confirm the commercial build.
- Dedicated workload capacity uses 230 allocatable vCPU per host as the supplied planning assumption. It is already net of overhead, is not measured throughput and is not a licensing metric.
- Workload hosts and dedicated management hosts are separate. Production control-plane and infrastructure nodes are shown explicitly. Two management hosts do not by themselves prove a supported HA/quorum placement; that finding remains open.
- The DPC graph and BoM include virtual Palo Alto and F5 HA pairs, internet, Pure Storage, Portworx, Rubrik, DNS, certificates, administration, monitoring, logging, image lifecycle and managed operations.
- Guest VM allocations are included in the dedicated host cost. Kubernetes control-plane and worker VMs run inside OVE; they are not a separate native OpenShift container target.
- A selected DR scope creates its own workloads, platform, storage and protection relationships. A planning copy assumes full workload capacity until recovery sizing is confirmed.

## Evidence and pricing

The immutable source estate retains its hash, workload identities, powered-off records and host evidence. Allocated disks are not measured utilization. The supplied sample contains 42 workloads, 170 vCPU, 420 GiB RAM and 15,164 GiB allocated disk, including three powered-off workloads. Its physical-core discrepancy is visible: the reported 672 cores must be reconciled with the confirmed 336 physical cores and 672 threads. Only an authorized reviewer can record that correction; the original evidence remains unchanged.

The USD DPC planning pricebook is separate from existing INR pricebooks. OVE is USD 2,500/node/year, ACM USD 1,800/node/year, Portworx USD 1,700/node/year and AAP USD 200/guest VM/year, using the supplied assumptions. Other DPC rates and floors are estimates, not NTT-approved commercial data. Annual subscriptions retain precision until the line total is rounded.

VVF and VCF are alternative source scenarios. Public reseller references are labelled as such, with source date and currency; they are not India MSRP. The default benefit view compares platform licensing only: VMware source subscriptions against OVE, ACM, Portworx and AAP at list planning rates. Hardware, storage, backup, connectivity and operations are assumed equal on both sides and excluded from the difference. Guest/application/security licence differences and migration investment are outside this comparison. The UI shows annual reduction and server-calculated three-/five-year licensing savings, without investment ROI or payback claims.

Planning FX and a retirement scenario remain editable. These assumptions do not confirm physical cores, release a source contract or approve target pricing. Strict evidence-only calculation remains available. The full BoM retains all target products and requested discounts. The annualized TCO engine remains available to legacy API requests; the UI now requests `comparison_scope: platform_licensing` and does not calculate whole-solution TCO. Hyperscaler snapshots cover their stated compute configurations only and cannot establish a comparable platform licensing saving. See [business-case methodology and research](migration-business-case.md) for scope, defaults and provider references.

## Authority and release

Assessments are persisted with their actor, settings, source fingerprint and exact opportunity revision. Apply reads the stored server candidate; it rejects stale assessments and client-supplied source confirmations or prices. Graph compilation, dependency generation, pricing and validation remain deterministic. The model proposes requirements and known components; it cannot set prices, roles, approvals or diagram shapes.

Unknown evidence remains assigned review work. Review submission is not quote release. Release still requires current technical and commercial approvals; Oracle CPQ writes follow the release transaction and must reconcile. Billing calculates read-only recurring deltas and proration. Real NTT SSO, CPQ and billing endpoints are not established by local tests.

## Validation

Latest automated checks: 404 backend tests passed, including rollback-only PostgreSQL checks; 60 frontend tests passed; TypeScript validation passed. The licensing-benefit tests cover scope persistence, line/headline FX reconciliation, three-/five-year projections, retained source subscriptions, unknown evidence, unsupported targets and independence from hidden TCO inputs or quote discounts. Existing planning-economics tests continue to cover the legacy full-TCO engine.

The supplied RVTools workbook was uploaded through the running UI. Assessment, saved-preview restoration, design apply, architecture, BoM, post-import chat and role-based review handoff were exercised. The imported count remained 42. D2 exports rendered the DPC and guest-Kubernetes graphs with the fixed vendor components. The automated suite covers source immutability, forged confirmations, stale apply, target pricing, host and licence arithmetic, DR scope and existing release gates.

Pricing, compatibility, management failure domains and actual NTT integration contracts remain explicit approval prerequisites. Physical microphone capture is still awaiting the user's Chrome test.

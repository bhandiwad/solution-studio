# Architecture decisions and existing-customer changes

## Implemented contract

`solution.platform` captures VMware, OpenShift Virtualization, OpenShift containers,
a mixed estate, or an explicit unknown. Individual nodes can select their platform.
Compute flavors remain capacity SKUs: choosing a platform does not silently grant
vendor entitlement or turn reference prices into an approved NTT catalog.

`node.zone` is the deployment site. `node.security_zone` independently captures
Internet, perimeter, partner/ingress DMZ, private application, private database,
and shared services boundaries. The canvas offers grouped zones and a free canvas.
Internet/DMZ traffic directly into the database zone is a blocking finding.
These logical zones do not prove deployed firewall policy.

Database nodes record topology, replica count, sync/async replication and failover.
Checks require primary plus replicas in instance quantity and flag single-instance
designs against 99.95% or higher availability. Local HA does not prove cross-site RPO.

DR requests propose every recoverable primary workload/dependency as a pending
recovery scope item. Users confirm inclusion or explain exclusion, choose standby
mode, and allocate priced capacity separately. One scope item does not mean one VM.
DNS exists as the unpriced `NTT-NET-DNS` template and participates in name-resolution
and recovery relationships when added. No DNS rate was invented.

## Inventory and change workflow

New opportunity → Existing customer imports the local ServiceNow-shaped inventory
fixture. Stable CI IDs, relationships, source snapshot ID and content hash are retained
in an immutable baseline. The existing revision/audit/RBAC path applies to every
mutation. Attempts to replace the baseline fail.

Current & proposed exposes both diagrams and resource/reservation changes. Backend
also reports relationship additions/removals. Prices are full-estate monthly amounts;
the difference is not a prorated bill or cancellation settlement. No external writes.

Verified live opportunity: Application capacity expansion & reserved capacity, Acme
Manufacturing. 12 → 16 medium VMs, 6 → 8 TB block storage, and 12-month reserved
application compute. INR 242,500 → 280,700/month (difference INR 38,200). Missing
operating/technical evidence still blocks quote approval.

## Rules, validation and integration boundaries

Separately editable policies cover DR scope, platform and database replication
confirmation. Structural invariants remain code-owned. Validation exposes engine
version, solution fingerprint and rulebook version. LLM proposals undergo schema,
catalog, quantity, dependency, topology, pricing and approval checks outside the model.
Natural-language interpretation is not deterministic. Vendor licensing, compatibility
and measured recovery performance still require qualified evidence review.

Connections stores immutable workspace-scoped endpoint/owner/mapping configuration
versions for ServiceNow, Oracle CPQ, Salesforce, billing and custom catalog APIs.
Bearer credentials are versioned in Vault. A durable, revision-bound read test uses
the platform HTTPS adapter (pinned destination, no redirects, deadline and bounded
JSON response). Native business mappings and writeback are not implemented. External
connectivity remains unverified until a customer endpoint and credential are supplied. The CMDB fixture works independently.
NTT federation still needs customer configuration through platform identity controls.

Voice uses authenticated multipart upload via Next/Flask to Sarvam `saaras:v3`, using
the existing retail credential stored in AgentFabric Vault. The browser gets no key.
Recording stops at 25 seconds; clips are limited to 6 MB and are not persisted.
Transcripts enter the editable chat draft. Actual provider transcription passed with
a generated 4.9-second WAV; physical microphone capture has not been verified.
API reference: https://docs.sarvam.ai/api-reference/speech-to-text/transcribe

## Verification

79 backend tests passed, including PostgreSQL tenant/RBAC/audit, immutable baselines,
MACD/RI delta, DB sizing, zone boundaries and DR defaults. Six frontend helper tests
passed. Production build and live browser checks cover inventory import, automatic
brief analysis, applied change totals, zone diagram and integration settings.

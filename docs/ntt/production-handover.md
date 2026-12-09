# NTT production handover

Use the launch scope agreed with NTT. The current workspace remains in planning
mode until individual identities and approved commercial data are supplied.

## Delivered controls

- Immutable revision/commercial/review/quote projections, tenant isolation and
  release-bound rule, price and validation evidence.
- Server-calculated architecture, quantities and prices; published rule trials and
  independent publication; unknown critical evidence cannot be treated as approval.
- Durable context/RFP, connector, review and CPQ operations with original actors,
  fenced leases, idempotency and reconciliation. Dedicated worker identity cannot
  impersonate a business reviewer.
- Scope-based readiness and server enforcement of production capabilities. An
  assessment launch does not demand every optional connector.
- Owned operational failures, safe recovery, worker health, loopback Prometheus
  metrics, alert rules, backup freshness and a disposable restore procedure.

## Inputs and decisions required from NTT

| Input | NTT owner | Required decision or evidence |
|---|---|---|
| Initial launch scope | Product sponsor | Assessment/reviewed proposals only, or quote issuance and named integration capabilities; pilot customers/users and acceptance deals |
| Identity | IAM/security | OIDC issuer/client configuration, provisioned people, confirmed group-to-role mapping, joiner/leaver policy, emergency access; real sign-in/revocation test |
| Commercial source of truth | Product + Finance | Approved SKU units/currency/rates/floors/costs, validity, bundles, licensing evidence, discount authority and proposal terms |
| Technical policy | Architecture + service owners | Supported offerings, HA/DR/backup/SLA assumptions, named rule owners, exception authority and golden reference solutions |
| Enabled integrations | System owners | Sandbox/service accounts and approved endpoint/mapping for Oracle CPQ, ServiceNow, Salesforce, catalog, billing or capacity, only as selected in scope; idempotency and readback evidence |
| AI and information handling | Security/data owners | Approved model/provider and regions, document classifications, retention/deletion, context-sharing and audit requirements |
| Operations | Infrastructure/SRE | Production domain/hosting boundary, backup destination/key ownership and retention, RTO/RPO, on-call groups and alert destination |
| Acceptance | Sponsor + security + users | Representative workflows, load/concurrency targets, UAT approvers and independent security assessment |

## Joint launch gates

The implementation is in place, but the following evidence must be collected on the
agreed environment: individual SSO/revocation; independently reconciled NTT reference
quotes; real in-scope connector round trips; alert firing/recovery at the receiver;
off-VM restoration; agreed load and security tests; and signed user acceptance.

A file-based approved pricebook is valid for an assessment launch; it does not require
a live catalog API. Billing is read-only true-up, never invoice creation. Exporting a
proposal does not issue or send a quote. Planning estimates remain visibly estimates.

The current single-VM deployment and local backup do not establish high availability
or disaster recovery. Do not claim an NTT production SLA until the infrastructure,
off-VM backup and recovery targets are agreed and tested.

See [operations runbook](operations-runbook.md) and
[hardening qualification](qualification-hardening-2026-12-09.md).

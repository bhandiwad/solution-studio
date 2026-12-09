# Solution Studio operations

Operate only the `ntt-solution-studio` Compose project. Never use host-wide Docker
stop/prune commands. CareerCalling and shared Nginx are outside this runbook.

## Launch scope

Set `NTT_LAUNCH_SCOPE` identically on API, Temporal worker, operations and monitor.
It is a deployment policy; browsers cannot override it. Default: `assessment`.
Add only accepted capabilities: `quoting`, `cmdb`, `crm`, `catalog_sync`, `billing`,
`capacity`. Assessment always includes identity, commercial evidence, data integrity
and operational checks. Optional connectors show **Outside launch scope**, not Pass.
An approved file-based catalog does not require the Catalog API connector.

Production mode enforces quote issuance, CPQ dispatch, sync and billing scope.
Planning retains the existing demonstration journey. Do not enable production mode
until NTT has supplied identities, commercial evidence and agreed acceptance.
Configuration readiness never claims independent production qualification.

## Worker identity

Run domain migration v3 and the host release migration before deploying this version.
Use `scripts/provision_ntt_worker.py` with the migration identity and workspace owner.
It upgrades the existing deterministic service identity, removes its old architect
membership and provisions a dedicated operations grant. Human members are unchanged.
Service principals cannot use business roles or appear in reviewer assignments.
Jobs recheck the original human actor. A worker grant cannot replace revoked authority.
Disable `ntt_worker_principals.enabled`, the service account, or workspace membership
to revoke execution. Do not reuse the worker credentials for interactive access.

## Monitoring

The Operations screen shows live worker status, failed work, delays, named request
owners and remedies. `/ntt/monitoring` requires an authorised architect/admin;
customers and other roles cannot read workspace-wide operational data.

Run `ntt-monitor` with the API configuration and scoped worker identity. Its port
9187 is published on VM loopback only, never through public Nginx. `/metrics` emits
fixed, low-cardinality Prometheus metrics without customer identifiers or payloads.
`/health` reports collection/worker/queue health. Database collection failures return
503 rather than cached healthy data. There is no external notification destination
configured by this change.

An NTT monitoring agent on the VM can scrape `127.0.0.1:9187/metrics` as job
`ntt-solution-studio`. Import `deploy/oci/monitoring-alerts.yml` and route the owner
labels to NTT's agreed on-call groups. Test alert firing and recovery at that actual
receiver before go-live. The rules include exporter availability, stale worker,
failed operations, delayed work, local backup freshness and low disk space.

### Worker stale

Threshold: no successful heartbeat for 120 seconds. Check the operations container,
its health probe, database connectivity and grant. Long-running work renews both its
lease and heartbeat. After correcting the cause, restart only `ntt-operations`.
Committed jobs resume; never edit lease tokens or mark jobs succeeded manually.

### Failed operation

Use Operations to identify the original owner and remedy. Fix the connector,
mapping, document or revoked identity before Retry. CPQ retries preserve the release
and idempotency key. Never create a replacement quote to work around an uncertain
write. Out-of-scope historical failures remain visible even when they do not block
that launch's readiness. They are not silently cleared.

### Delayed operation

Threshold: runnable work overdue by five minutes or an expired execution lease.
Check worker health and provider/connector timeouts. A delayed retry whose scheduled
retry time has not arrived is not overdue. A second worker may reclaim an expired
lease; the old worker cannot commit completion. Scale only after checking database
connections, downstream limits and measured workload concurrency.

### Monitor unavailable

Check the monitor process, database and scoped grant. Scrape failure is an incident,
not a zero-valued healthy report. Keep its loopback binding and read-only status mount.

### Backup stale

The existing daily backup script publishes an atomic completion timestamp only after
`pg_dump` and archive-list validation succeed. No success within 26 hours is critical.
Check cron output, archive permissions and disk space; run a backup after correcting
the cause. This measures a local backup, not off-VM replication or full restore proof.

Run `deploy/oci/restore-check.sh PATH_TO_TRUSTED_DUMP` during an agreed maintenance
window. It restores into a uniquely named disposable database and deletes only that
database. A readable archive is insufficient: also run domain integrity checks with
a maintenance identity against the restored copy and verify required documents and
released quotes. Record elapsed time and compare with NTT's RTO/RPO. Never replace
the live database without an approved recovery plan accounting for subsequent writes.

### Disk low

Threshold: less than 5 GiB free. Inspect NTT backup/log growth and capacity. Do not
prune shared images, delete commercial evidence, or touch other applications. Off-VM
encrypted backup destination and retention remain NTT deployment inputs.

## Release and recovery

Run the database, authority, scope, queue-recovery and full proposal journeys in an
isolated environment. Build frontend and backend from the same verified manifest.
Keep immutable image digests, source commit, previous configuration and backup.
Rollback code with additive tables retained and the matching host schema stamp;
never erase committed post-release business data to make old code start.

Before production, NTT must confirm: SSO groups/users; launch scope and SKU coverage;
approved rates/rules/terms; enabled connector mappings; model/data-processing policy;
monitoring receiver and on-call owners; backup destination/retention/RTO/RPO; workload
and latency targets; independent security and business acceptance.

# Hosted Deployment

This is the Solution Studio application on AgentFabric, hosted with a Vercel frontend and an isolated Oracle VM stack. It does not replace the local demo or the VM's existing CareerCalling application.

## Boundaries

- Frontend: `https://ntt-solution-studio.vercel.app/ntt`.
- Temporary gateway: `https://ntt-api.80-225-212-72.sslip.io`.
- Vercel contains the UI and one non-secret setting, `NTT_API_ORIGIN`. Its middleware checks sessions through the gateway. All `/api/*` requests are rewritten to that gateway before local API files.
- Oracle runs the unchanged AgentFabric NextAuth/proxy boundary, Flask domain API, dedicated Temporal review worker, PostgreSQL, Redis, Vault and research search service. Browser identity headers cannot authenticate directly to Flask; Flask binds only to VM loopback.
- Provider credentials, session signing, internal API authentication and database credentials stay on Oracle. Database DDL uses a separate maintenance job; the application login has no owner, DDL, inherited-role or RLS-bypass privileges. The NTT agent ledger uses a second restricted login with tenant/workspace RLS.
- A fresh hosted organization contains synthetic reference documents, customers and reviewer personas. These do not represent NTT SSO accounts, approved commercial rates, contracts or actual stakeholder sign-off.
- Existing Oracle CPQ, ServiceNow and billing connectors still require real endpoint/mapping configuration. An approved/exported proposal does not become a reconciled CPQ quote merely because the application is hosted.

## Source And Build

Use AgentFabric host commit `803a8bc4b29fd4bd13763015e05e75f9a4c4c250` and the reviewed Solution Studio overlay. Stage an isolated checkout; never run the installer over a dirty working demo. The installer checks hashes and preserves backups.

The deployment backend layers the host source plus the overlay onto the tested ARM64 AgentFabric Python dependency image. Initial base image ID: `sha256:87c0e81fce53d39fba1c5bf57c76fc9f22a2a2e25b806b63ac814343b1bacb19`. Use `AGENTFABRIC_IMAGE` with a reviewed replacement when updating dependencies. The standalone harness is pinned by the host at `pandita-agent 0.6.2`; the Fabric adapter is `0.1.0`. The existing `scripts/install_d2.py` verifies and installs D2 v0.9.0.

Build **two frontend staging directories** from the same reviewed client:

1. Both: rename the original `next.config.ts` to `agentfabric.next.config.ts`, then copy `deploy/oci/next.config.ts` into place.
2. Oracle gateway: retain the host's original `src/middleware.ts`. Build with `deploy/oci/Dockerfile.frontend`. Do not set `NTT_API_ORIGIN` here; the gateway must not proxy requests back to itself.
3. Vercel: replace `src/middleware.ts` with `deploy/oci/middleware.ts`, and copy `deploy/oci/vercel.json`. Set the framework to Next.js, not Other. Configure only the HTTPS `NTT_API_ORIGIN` in the linked Vercel project, then deploy from the staged client directory.

No credentials, databases, uploads or generated customer proposals belong in Git or the Vercel upload directory. Keep generated secrets outside the build context. The bootstrap owner email/name are explicit `--email` and `--name` arguments to `bootstrap_workspace.py`; its password is read only from the private mount.

## VM Setup And Upgrade

The current installation uses `/home/ubuntu/solution-studio/release`, adjacent private `secrets`, `validation` and `backups` directories. `compose.yaml` references `host/server`, `host/scripts` and `host/deploy/oci`. Set `DEPLOY_UID`/`DEPLOY_GID` to the owner of the private secret files (1001 on this VM).

Generate distinct high-entropy private secret files, reuse only the expressly authorized provider credentials, and run `prepare_env.py` with the canonical Vercel URL. It never prints values. The files and parent directory must be private. Start database, Redis, Vault, Temporal and search, then run in order:

```sh
docker compose --profile maintenance run --rm migrate
docker compose --profile maintenance run --rm migrate python /opt/ntt-deploy/configure_agent_login.py
docker compose --profile maintenance run --rm vault-init
python3 host/deploy/oci/prepare_env.py ../secrets --frontend-url https://ntt-solution-studio.vercel.app
docker compose up -d ntt-api vault-maintenance ntt-worker ntt-web
```

The explicit migration first prepares base tables, applies host access migrations 001/002 in a transaction, then runs the host's fail-closed migration and restricted-role verification. Startup uses `DB_SCHEMA_MODE=verify`. Do not suppress migration warnings or give runtime logins schema-owner privileges.

The existing Nginx gets only the new NTT virtual host. Back up its configuration, validate with `nginx -t`, then reload. Connect its container to `ntt-solution-edge`; reconnect it if a separate CareerCalling deployment **recreates** that container. NTT's API and database remain outside that edge network. Public account registration is denied. Certificate renewal uses the pinned Certbot image and the dedicated ACME webroot; the installed daily job validates Nginx before reload.

Before upgrades, run `backup-database.sh`, retain the previous images/source and securely preserve the Vault recovery files and credential files. Restore to a disposable database before any destructive migration. Never use `docker compose down -v`, indiscriminate image pruning, or an ownership-unaware rollback after new business writes. The daily database backup retains seven days locally; off-VM backup and a fully rehearsed disaster-recovery plan are still operational follow-ups.

## Operational Checks

- API: `/health/readiness` on loopback port 5081 verifies the dependencies used by this app. The host's comprehensive health endpoint also includes services outside this deployment and is not the NTT readiness gate.
- Public: anonymous workspace access must return 401; sign-in must establish a session and allow `/api/platform/ntt`. Public registration must return 403.
- Exercise a real model proposal/apply, RFP delegation with actual agent receipts, multipart RVTools import, source preservation, named review transitions, immutable release and PDF/Word/SVG exports. Check reloads through Vercel, not just the loopback API.
- The certificate must validate normally. The VM's existing application must continue responding.
- Watch disk use and the bounded container logs. Do not print environment files or connection URLs in diagnostics.

This is a single-VM deployment with renewable Vault tokens and file-based Vault storage; recovery material is private on the same VM. It is not HA, enterprise KMS auto-unseal, NTT SSO, or a proven production CPQ/billing integration.

## Deployment Verification — 16 November 2026

- Browser: signed in through the canonical Vercel address, opened a saved reviewed migration, rendered the proposal sections and requested a PDF download.
- Live Design Together: OpenRouter proposal and apply preserved **10 RHEL 9 VMs**, 1 TB storage, backup and **no DR**. The real harness contribution was recorded. This uncovered and fixed an OS-version/VM-count parsing bug.
- RFP: a synthetic private-cloud DOCX completed with 31 extracted clauses and contributions from the technical, commercial and legal/delivery agents. This exercised the hosted model and agent ledger, not mocked model responses.
- Full Vercel API journey: the checked-in 24-VM RVTools workbook passed import, assessment, architecture, persisted edits, architect/product/delivery/finance reviews, release and PDF/Word/SVG exports. Reviews used the authorized administrator's synthetic personas and explicit fixture evidence; they are not real stakeholder sign-off. Validation deal: `1e9e2be8-5e07-4f78-baa6-d9470ce07bc0`.
- Temporal independently reported that deal's `NttDealReview` workflow as `COMPLETED`. After the final image refresh, sign-in still worked, the saved deal remained approved, anonymous workspace access returned 401 and public registration returned 403.
- The 60 measured domain requests in that sequential run had a 0.57 s median, 0.96 s observed p95 and 1.51 s maximum from the VM through Vercel. Model generation was measured separately at 20.8 s; applying that proposal took 1.06 s. These are a single-run observation, not a load test or latency commitment.
- CPQ correctly returned `not_configured` and `quote_ready=false`. No customer quote or invoice was sent. Real CPQ, billing, CMDB and NTT SSO remain integration work.
- Focused checks passed: 16 AI-identity/requirement tests, 2 credential-log tests, 3 Vercel session-boundary tests and 4 overlay-installer tests. Manifest verification covered 329 application files; Python compilation and both frontend production builds passed.
- TLS validated; the first scheduled-backup script produced a readable PostgreSQL archive. Certificate renewal and daily local database backups are installed. Physical microphone capture, multi-user load, off-VM restore and disaster recovery were not qualified by these checks.

Private raw reports and credentials are kept outside Git in the deployment's `runtime` directory locally and `validation`/`secrets` directories on the VM. The account handover file is not a repository artifact.

Deployed backend image: `sha256:fe33892d4f93dfd25c4ab39e580722ab31c18c329194b89c32eada871fff59a3`. Oracle gateway image: `sha256:1214ff64e027843955cb83af027128f59baad187fb30a62d634c360741bfe48c`. Vercel deployment: `dpl_JAuu2BYm7MVRwCjULKKHNFnch4ug`.


## Oracle Upgrade — 9 December 2026

The API, dedicated Temporal worker, durable operations worker and Oracle UI gateway
are deployed as the `20261209` images. The matching Vercel frontend was built and promoted to the canonical public address.
Vercel reports deployment `dpl_CRAp3ecuii1P6MXT97i3TafpaxoJ` Ready. The previous
frontend deployment is `dpl_GneeGBT2HsyQbaCgSH2mBQcHzMT3` for rollback.
The gateway UI remains available at the temporary HTTPS gateway above.

- Backed up the live database, restored into an isolated rehearsal database and
  ran both the domain migration and the host release migration. The restricted
  runtime identity passed its DDL/RLS checks. The live cutover took a second backup.
- Seven existing opportunities and two released snapshots retained identical
  hashes across migration. All five relational-integrity checks passed afterward.
- Provisioned a non-interactive operations identity with workspace scope. The
  durable worker has a current heartbeat; no customer credential was printed.
- Hosted acceptance through Vercel passed the 24-VM import, assessment, architecture,
  four persona reviews, immutable release and PDF/Word/SVG exports. Temporal
  independently completed the review workflow. This uses synthetic review evidence,
  not actual NTT sign-off. Validation deal: `a4dcc922-3fea-45cb-892d-541252a33700`.
- Live Design Together preserved 10 RHEL 9 VMs and no DR through propose/apply.
  Context extraction and RFP parsing/analysis completed through the durable worker.
  The RFP recorded three real specialist contributions. No manual analysis-step
  calls were needed. Validation RFP: `8bc9346a-03b9-4ece-8dc9-fd0a6e495708`.
- Sixty domain requests had median 0.68 s, observed p95 1.06 s and maximum 1.48 s.
  Live model generation took 17.75 s. These are sequential acceptance observations,
  not load-test results or latency commitments.
- Anonymous workspace access is denied. CPQ remains unconfigured: release stays
  unready for sending, and its durable delivery is visibly held for operator review.
  No quote or invoice was sent. NTT identity, approved rates and connector contracts
  still need configuration and live acceptance before production qualification.
- All four CareerCalling containers and seven unchanged NTT dependency containers
  retained their IDs and start times. CareerCalling and NTT readiness returned 200.
- At the user's request, stopped the separate `agentfabric-cloud` stack (20
  containers) and its managed workspace (3 containers). Volumes, images and
  configuration remain intact. Shared Nginx was neither restarted nor reconfigured.

Release sources, image metadata, both database backups, previous compose settings
and private verification reports are retained under
`/home/ubuntu/solution-studio/releases/20261209`. The active compose overlay is
`/home/ubuntu/solution-studio/release/compose.override.yaml`. Runtime secrets stay
in the existing private secrets directory. Do not start the separate AgentFabric
stack as part of a Solution Studio rollout.

Rollback requires the previous API/gateway images and the corresponding host schema
revision stamp; preserve additive domain tables and all writes made after cutover.
Restore the database backup only under an explicit recovery decision that accounts
for subsequent business writes. Do not use `down -v` or shared-host pruning.

### Vercel Publication Verification

All 101 staged client application files matched the release manifest. The Next.js
production build, type check and static generation passed. After promotion, the
canonical hostname resolved to the new deployment. A real credentials session
loaded `/ntt` and all 21 referenced scripts; the Operations, readiness and Customers
API reads passed. The saved 24-VM validation opportunity remained approved and its
release correctly remained unready for CPQ sending. A browser check rendered the
public sign-in screen. CareerCalling still returned HTTP 200; its container IDs and
start times, plus the seven unchanged NTT dependencies, matched the pre-upgrade
snapshot. No further database or worker restart was needed for Vercel publication.


## Enterprise UI Deployment — 10 December 2026

- Deployed the `ux/enterprise-polish` frontend from `21e2f8b` to the existing
  canonical Vercel address. Deployment `dpl_9WfaqWGDkv7u2U4vPrHxYpFZ4TiD`
  reached Ready before promotion. Previous deployment for frontend rollback:
  `dpl_2TDYQu778xTa4cMbB55PkG1L4JnW`.
- Corrected audit subject resolution in `613931e`: use the catalog customer
  list and the stored RFP context customer name. A regression test covers
  org/workspace-scoped lookup and deal/RFP labels.
- Only the isolated Oracle `ntt-api` service changed to
  `ntt-solution-studio-api:20261210-ux`, layered on the deployed r9 image.
  A database backup and previous compose configuration were retained. No schema
  migration, worker restart, gateway rebuild or CareerCalling update was needed.
  CareerCalling container IDs and start times remained unchanged.
- Validation: 382 manifest files verified; all 105 staged frontend files matched
  the branch; 180 frontend tests passed; 36 focused backend tests passed and one
  opt-in database test was skipped. Vercel compilation and type checking passed.
- Authenticated checks through the canonical URL passed login, anonymous access
  protection, static assets, 12 saved opportunities, two saved deal graphs and
  commercial responses, integrations, operations and 20 named AI audit records.
- Browser checks confirmed the compact deal header, Design Together, primary/DR
  architecture, Architect review handoff and named AI Audit listing. No approval,
  quote release, new model run or customer-data edit was performed. This was a
  deployment smoke check, not a repeat of the complete commercial acceptance suite.

# AgentFabric Installation

Solution Studio is an application overlay, not a replacement for the host. Keep the host's dependency locks and authentication/tenancy configuration. The compatibility reference is `803a8bc4b29fd4bd13763015e05e75f9a4c4c250`; newer hosts must retain the interfaces checked by the installer and pass the application suite.

## Current Host Compatibility

The reference now includes AgentFabric's scoped application access and the separately packaged `pandita-agent` 0.6.2 runtime. Keep the host's immutable runtime pin (`5c4f800757ec542b285b1c6a9a8d848e8d650425`) and dependency locks. An import check or overlay dry run does not establish runtime compatibility.

- Fresh NTT workspaces register their application type and explicit entry grant. Domain personas and customer account bindings still apply independently.
- Organisation governance ceilings continue to fail closed for AI paths without integrated metering; this overlay does not bypass those controls.
- The context migration grants the NTT runner read-only access to the current harness schema version and workspace policies. It cannot edit those policies. Run AgentFabric's application-owned migration, never the standalone harness migrator against the Studio database.
- Re-run the scoped HTTP, context/delegation, customer-isolation and review/release tests when upgrading the host. Do not overwrite newer host application changes with an older overlay.

Verification on 16 November 2026: **29 backend checks passed, 3 live-provider cases skipped; 165 frontend tests passed; 4 installer tests passed**. The backend run used an empty PostgreSQL container and the updated AgentFabric image with source at the reference commit plus this overlay. It exercised the real harness/delegation ledger, customer isolation, HTTP upload boundaries, governance denial and the clean 24-VM approval/release journey. Model outputs, authentication tokens and CPQ transport were fixtures; this does not establish hosted login, live-model, Oracle, billing or browser acceptance. The running local workspace was not modified.

## Hosting

Vercel requires an externally reachable AgentFabric installation; Docker-only hostnames cannot be used. The `deploy/oci` templates describe the isolated Oracle VM stack. Check the actual deployed image and configuration before upgrading; this document does not establish the current live version. The December readiness and operations hardening changes were deployed to the isolated Solution Studio stack after a restored-database rehearsal. See `docs/ntt/qualification-hardening-2026-12-09.md` for the evidence and remaining NTT acceptance gates.

Keep secrets and identity resolution on the server. Preserve document intake beyond [Vercel's 4.5 MB function request limit](https://vercel.com/docs/functions/limitations) through an authenticated upload origin or direct-upload contract. Do not expose the Flask API directly to browser-supplied identity headers or silently shrink the existing upload limits. Select and test the final routing with the hosted backend before publishing a working deployment URL.

## Required Host Interfaces

- Flask platform blueprint registers `routes.ntt.ntt_bp` under `/api/platform`.
- Platform schema includes `services.ntt.schema.TABLES`, enforced tenant row policies and immutable event triggers.
- `services.platform.workspaces` and `versions` provide authenticated transactions and provisioned workspace membership.
- Next.js `/api/platform/[...path]` uses `forwardRequest`, server-resolved identity and the internal shared secret. Do not expose an unauthenticated direct API as a shortcut.
- The standalone `/ntt` shell still uses the host authentication provider. Enterprise OIDC must intersect confirmed groups with provisioned roles.
- `pandita-agent-harness` provides the durable runner, tenant ledger and bounded provider interface. AgentFabric supplies model selection and Vault credentials.
- Shared adapter transport provides destination validation, bounded HTTP responses and secret resolution for connectors.

## Dependencies

Use Python 3.12 and the host's backend environment; Node 20+ and the host's locked Next.js/React/TypeScript dependencies. Application imports include Flask, psycopg2, SQLAlchemy, Temporal, httpx/requests, jsonschema, openpyxl, python-docx, pypdf, ReportLab and the shared harness. The UI uses React, Next.js, Lucide, React Flow and the host utility libraries. Do not substitute an unpinned fresh dependency set for the host lockfiles.

Architecture exports require **D2 v0.9.0**. After copying the application, install it in the backend image, as root during image build:

```dockerfile
COPY scripts/install_d2.py /tmp/install_d2.py
RUN python /tmp/install_d2.py
```

The script verifies the release checksum for Linux amd64/arm64. A different D2 version intentionally fails closed. PDF OCR uses `pdftoppm` and `tesseract`; voice requires a working browser microphone and configured Sarvam credentials. See the host configuration for model and Vault settings. This repo contains none of those credentials.

## Database Upgrade

Run host schema migrations using its migration/admin identity, not the restricted application role. Fresh installations load the schema through `services.ntt.schema.TABLES`. For an existing installation, the supplied context, RFP and customer-scope migration scripts are idempotent:

```sh
PYTHONPATH=server python scripts/migrate_ntt_customer_scope.py
PYTHONPATH=server python scripts/migrate_ntt_rfp.py
PYTHONPATH=server python scripts/migrate_ntt_context.py
PYTHONPATH=server python scripts/migrate_ntt_domain.py
```

Review the scripts against your host's migration procedure first. The context script installs the shared agent ledger and restricted `ntt_agent_runtime` role. None of these scripts assigns customer accounts or approves proposals.

A real `customer` member must have `ntt_members.customer_id` assigned by the account-provisioning administrator. An unbound customer receives no deal access. The browser cannot grant that binding. The existing `demo-admin` persona preview remains available within its provisioned workspace; it is not enterprise SSO provisioning.

## Updating an Existing Host

Run the overlay installer without `--apply` to verify compatibility and count changes. It rejects application files that differ from both the reviewed host baseline and this overlay. Merge and review newer host changes before updating the compatibility manifest; a backup alone does not make overwriting them safe. With `--apply`, it creates a timestamped backup directory in the host root and writes a `restore.json` inventory. Keep that directory private and out of Git. It contains previous source files, not a database backup. The installer rolls back replaced files if a copy fails; it does not start services or run migrations.

Rebuild the backend/frontend using the host deployment procedure, run the focused regression suite, then verify `/ntt` with the relevant role. Do not replace shared platform files wholesale. Keep real CPQ credentials disabled during local testing; connector simulation is not a live quote or invoice.

`setup_ntt_reviewers.py` is an explicit walkthrough utility that provisions personas and may refresh/re-submit pending designs. It is not part of installation and must not run against production automatically. `seed_ntt_context_library.py` publishes labelled planning references only when deliberately invoked by an authorized actor.

See [production foundation](ntt/production-foundation.md) for the new revision ledger, customer registry, approved-rate configuration, production access controls and remaining qualification work.

The version-2 domain migration also installs workload/catalog/review/quote records
and the durable job queue. Deploy `scripts/run_ntt_worker.py` as a separate supervised
process with a provisioned NTT integration identity. API and worker must use the same
mode and approved catalog. Use `--recover-pending --once` only when upgrading old
unfinished requests after stopping the old workers. Run `scripts/check_ntt_readiness.py`
for read-only integrity and configuration checks. Exact rollout and recovery behavior
is documented in [production data and integrations](ntt/production-foundation.md).

For the OCI template, set `NTT_WORKER_USER` and `NTT_WORKER_ORG` in the existing
private backend environment and start the `durable` Compose profile after migration.
It adds `ntt-operations` alongside the existing Temporal `ntt-worker`, with no new
published port. The profile is opt-in so installing source files cannot silently
start processing an existing tenant. This repository change does not start it on
the deployed VM.

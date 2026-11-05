# AgentFabric Installation

Solution Studio is an application overlay, not a replacement for the host. Keep the host's dependency locks and authentication/tenancy configuration. The compatibility reference is `4c8fd88a230532f08750a1b893142a28452b237d`; newer hosts must retain the interfaces checked by the installer and pass the application suite.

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
```

Review the scripts against your host's migration procedure first. The context script installs the shared agent ledger and restricted `ntt_agent_runtime` role. None of these scripts assigns customer accounts or approves proposals.

A real `customer` member must have `ntt_members.customer_id` assigned by the account-provisioning administrator. An unbound customer receives no deal access. The browser cannot grant that binding. The existing `demo-admin` persona preview remains available within its provisioned workspace; it is not enterprise SSO provisioning.

## Updating an Existing Host

Run the overlay installer without `--apply` to verify compatibility and count changes. With `--apply`, it creates a timestamped backup directory in the host root and writes a `restore.json` inventory. Keep that directory private and out of Git. It contains previous source files, not a database backup. The installer rolls back replaced files if a copy fails; it does not start services or run migrations.

Rebuild the backend/frontend using the host deployment procedure, run the focused regression suite, then verify `/ntt` with the relevant role. Do not replace shared platform files wholesale. Keep real CPQ credentials disabled during local testing; connector simulation is not a live quote or invoice.

`setup_ntt_reviewers.py` is an explicit walkthrough utility that provisions personas and may refresh/re-submit pending designs. It is not part of installation and must not run against production automatically. `seed_ntt_context_library.py` publishes labelled planning references only when deliberately invoked by an authorized actor.

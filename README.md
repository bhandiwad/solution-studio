# Solution Studio

NTT DATA Solution Studio turns requirements, RVTools inventories and RFPs into reviewed architectures, bills of materials and commercial proposals. It is an **application within AgentFabric**, with its own `/ntt` UI. This repository contains the application layer; authentication, database access, model credentials, the agent harness and shared connector transport come from the AgentFabric host.

## Capabilities

- Design Together: conversational proposals, voice intake, guided choices and templates.
- VMware migration intake and licensing comparison, with explicit assumptions and editable cost scenarios.
- Organisation, customer and deal context with publication, source citations and agent contributions.
- RFP extraction and delegated technical, commercial, legal and delivery analysis.
- Server-generated architecture, application/recovery/management views, editable connections and D2/SVG exports.
- Versioned rules, catalog dependencies, pricing, discounts, named reviewers and review ageing.
- PDF/Word proposals; revision-bound release, durable Oracle CPQ outbox/reconciliation and read-only billing delta.

The model proposes. Server code owns authorization, calculations, catalog validity, architecture generation, approval transitions and release. Planning rates and profiles are labelled estimates. Savings are calculated; positive savings are never guaranteed.

## Repository Layout

| Path | Contents |
| --- | --- |
| `server/services/ntt` | Domain services, rules, catalog, graph, agents, release and integrations |
| `server/services/context_handler` | Bounded PDF/OCR, Word and spreadsheet parsing |
| `server/routes/ntt.py` | Authenticated Flask API |
| `client/src/app/ntt` | Application UI |
| `client/src/app/api/platform/ntt` | Authenticated artifact-download proxies |
| `server/tests/ntt`, `client/tests/ntt` | Regression and acceptance tests |
| `docs/ntt` | Decisions, integration contracts and verification evidence |
| `integration/manifest.json` | Reviewed application files and host compatibility reference |

## Install into AgentFabric

Use your existing AgentFabric checkout and its documented environment setup. The compatibility reference is host commit `803a8bc4b29fd4bd13763015e05e75f9a4c4c250`. The installer checks the required integration hooks before writing; it does not download or publish the host platform.

```sh
python3 scripts/install_into_agentfabric.py /path/to/agentfabric
python3 scripts/install_into_agentfabric.py /path/to/agentfabric --apply
```

The first command is a dry run. The second backs up changed files and installs only the manifest-listed application files. Stop/rebuild the relevant host services using the host's deployment procedure; the installer never restarts them or changes deal data. The host must already provide its platform blueprint/schema registration, authenticated Next.js proxy, OIDC integration and shared harness. See [installation](docs/installation.md) for dependencies and migrations.

Never copy a local `.env`, credentials, database dumps, uploaded RFPs or generated quotes into this repository. There are no live NTT endpoints or credentials here. Connector contracts require configuration and confirmation before production writeback.

## Validation

Run application tests **inside the configured host environment**, after applying the overlay:

```sh
cd /path/to/agentfabric/server
PYTHONPATH=.:tests/ntt python -m pytest -q tests/ntt
cd ../client
node --test tests/ntt/*.cjs
```

Database and provider tests are opt-in. Use a disposable database, never the demo or production database: some fixtures need schema/role creation privileges. See [test guide](docs/testing.md) and [review results](docs/review-2026-11-05.md).

CI in this application repository checks the package, Python syntax and installer protections. The complete integration suite needs AgentFabric and its configured dependencies; a green package job is not evidence of live NTT integration.

## Hosted Deployment

See [Vercel and Oracle deployment](docs/ntt/hosted-deployment.md) for the authentication boundary, build profiles, migrations, backup and operational limits.

## Data and Notices

The clean 24-VM workbook and context profiles are synthetic planning examples. Catalogs contain assumptions and reference rates, not an approved NTT commercial offer. Reference diagrams and product names do not establish vendor certification or entitlement. The fixed icon assets retain their notices in `server/services/ntt/data/diagram_icons`.

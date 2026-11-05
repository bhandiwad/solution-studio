# Test Boundaries

Run the application suite in the AgentFabric host after installing the overlay. Use its locked dependencies. Package CI alone cannot validate host identity, PostgreSQL policies, model-provider access or external integrations.

## Unit and Frontend Tests

```sh
cd server
PYTHONPATH=.:tests/ntt python -m pytest -q tests/ntt
cd ../client
node --test tests/ntt/*.cjs
node node_modules/typescript/bin/tsc --noEmit --incremental false
```

The proposal contract tests use an explicit provider-boundary fixture. It exercises the actual provider adapter and response validation with fixture model outputs. It does not bypass authorization in application code. Scoped harness/delegation tests exercise the real runner and ledger separately.

## Database Acceptance

Point `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` at a **disposable database**. Fixtures create isolated schemas and restricted roles with forced row-level security; their bootstrap identity needs schema and role creation rights. Do not grant these privileges to the production application role.

Initialize the shared agent ledger and `ntt_agent_runtime` permissions in that disposable database when testing the harness. The grants are defined in `scripts/migrate_ntt_context.py`; the context tables themselves are created by the isolated fixtures. Then enable only the applicable cases:

| Flag | Coverage |
| --- | --- |
| `PLATFORM_DB_TEST=1` | Authenticated HTTP routes, tenancy, roles, uploads, optimistic revisions, release and reconciliation |
| `NTT_WALKTHROUGH_TEST=1` | Full reviewed-release walkthrough, context publication and delegated-agent ledger |
| `NTT_RFP_DB_TEST=1` | RFP analysis-to-deal handover with isolated model outputs |
| `NTT_WALKTHROUGH_FIXTURES=/absolute/path/scripts/fixtures` | Explicit fixture location when tests run outside the checkout |
| `NTT_WALKTHROUGH_WORKBOOK=/absolute/path/clean24.xlsx` | The included synthetic 24-VM workbook |
| `NTT_85_WORKBOOK=/absolute/path/supplied85.xlsx` | User-supplied 85-VM workbook; not distributed here |
| `NTT_LARGE_ESTATE_WORKBOOK=/absolute/path/large.xlsx` | Optional larger-estate, discount, DR, approval and export acceptance |

The 85-VM test requires its workbook whenever the walkthrough flag is enabled. If you do not have it, exclude `test_85_walkthrough_acceptance.py`; do not invent a passing run. The clean 24-VM fixture has a fixed SHA-256 checked by its test helper.

`NTT_LIVE_MODEL_TEST`, `NTT_LIVE_RFP_TEST` and `NTT_LIVE_ADVICE_TEST` make real model calls and require configured credentials plus approved test inputs. Leave them unset for offline acceptance. Tests with a CPQ simulator verify the released payload, retry and reconciliation contracts; they do not prove the live Oracle endpoint, NTT field mapping, SSO tenant, billing system, SMTP delivery or physical microphone.

## Review Regressions

- `test_security_review.py`: account-bound customer reads, denied cross-account exports/research, missing bindings, bounded normal/chunked voice uploads and large multipart documents.
- `test_document_review.py`: sparse/dimensionless spreadsheets, bounded processing capacity, stale retry protection and split-RFP source attribution.
- `test_read_performance.py`: connection lifetime, immutable history, current proposal retention and measured 85-workload history size.

See [the review report](review-2026-11-05.md) for the actual verification performed on this version.

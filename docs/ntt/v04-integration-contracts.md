# Version 0.4 integration contracts

The application records a release before it contacts Oracle CPQ. A complete review is necessary but is not a quote. Exporting D2, SVG or Mermaid does not release a quote. NTT endpoint URLs, field mappings, contract confirmation and credentials are deliberately unset until provided by the integration owner.

## Release and Oracle CPQ

`release.commit` runs inside the locked workspace/deal transaction. It revalidates the design, pricing completeness, graph lint, all mandatory rules and every required reviewer. Review records bind the complete solution, rulebook version and content, and selected pricebook content to server-computed hashes. Historical approvals without those bindings require fresh review. Product, Architecture and Delivery approve every release; Finance also approves prices outside delegated authority. The transaction inserts an immutable release, a durable outbox item and an audit event together. It makes no network request.

The release endpoint then calls `cpq.dispatch` after commit. The dispatcher claims the outbox item using a bounded lease. A retry retains `ntt-release-<release UUID>` as its idempotency key. The configured CPQ endpoint must guarantee deduplication for that key. Exactly-once behavior cannot be promised without this downstream guarantee.

The CPQ connector sends the released line identities, SKU, quantity, billing unit, unit price, line total, one-time flag, commitment term, currency, quote totals and the pinned GST tax basis, rate and amounts. The configured same-host read path retrieves the created quote. The readback must match the customer, release ID and digest, pricebook, overall contract term, and every released line and total with no extra or duplicate lines. Quote identity, CPQ response version and returned line IDs are retained. A POST acknowledgement alone never makes a quote ready. If POST succeeded but readback failed, acknowledged IDs are retained and the next retry uses the same key. The UI reports `pending`, `processing`, `not_configured`, `failed`, `mismatch` or `reconciled`; only a reconciled release of the current approved revision is quote-ready.

In **Connections → Oracle CPQ → Field mapping and operating contract**, a workspace administrator can edit the mapping and explicitly confirm it. The server supplies the confirmer and timestamp. The flat mapping contract is versioned with the connection:

```json
{
  "kind": "oracle_cpq_v1",
  "version": "ntt-approved-mapping-1",
  "supports_idempotency": true,
  "pricing_precision": {
    "unit_price_decimals": 2, "line_total_decimals": 2,
    "rounding": "half_up", "line_total_authoritative": true
  },
  "read_path": "/quotes/{quote_id}",
  "request_fields": {
    "idempotency_key": "idempotency_key", "release_id": "release_id",
    "release_digest": "release_digest", "customer_id": "customer_id",
    "pricebook": "pricebook", "currency": "currency", "term_months": "term_months",
    "monthly_total": "monthly_total", "setup_total": "setup_total",
    "tax_basis": "tax_basis", "tax_rate_percent": "tax_rate_percent",
    "monthly_tax": "monthly_tax", "setup_tax": "setup_tax", "lines": "lines"
  },
  "response_fields": {
    "quote_id": "quote_id", "version": "version", "idempotency_key": "idempotency_key",
    "release_id": "release_id", "release_digest": "release_digest", "customer_id": "customer_id",
    "pricebook": "pricebook", "term_months": "term_months", "currency": "currency", "monthly_total": "monthly_total", "setup_total": "setup_total",
    "tax_basis": "tax_basis", "tax_rate_percent": "tax_rate_percent",
    "monthly_tax": "monthly_tax", "setup_tax": "setup_tax", "lines": "lines"
  },
  "line_fields": {
    "external_line_id": "external_line_id", "sku": "sku", "quantity": "quantity",
    "unit": "unit", "unit_price": "unit_price", "total": "total",
    "one_time": "one_time", "commitment_months": "commitment_months"
  },
  "response_line_fields": {
    "external_line_id": "external_line_id", "sku": "sku", "quantity": "quantity",
    "unit": "unit", "unit_price": "unit_price", "total": "total",
    "one_time": "one_time", "commitment_months": "commitment_months", "line_id": "line_id"
  }
}
```

This is an application adapter contract, not a claim about an NTT Oracle deployment's existing fields. NTT must confirm its Commerce process, endpoint, stable customer and product identifiers, permissions, deduplication behavior and field mapping. Nested Oracle payloads require an integration adapter exposing the confirmed contract. Credentials remain in Vault. The adapter uses the platform's bounded HTTPS transport and pinned destination validation.

The confirmed precision policy preserves the released line total. Annual subscription rates are divided by twelve before quantity is applied, so a displayed two-decimal unit rate multiplied by quantity can differ by a few cents from the released total. CPQ must retain both released amounts and return them exactly; it must not replace the line total by multiplying the rounded unit rate.

## Billing true-up

The billing action accepts an effective date, not rates. The target recurring charges come only from the current immutable release. The billing connector performs a GET and validates the returned customer, currency, version, subscription identities, units, quantities, prices and commitment dates. It records the calculation for audit; it has no invoice-write method.

The confirmed contract is:

```json
{
  "kind": "billing_read_v1",
  "version": "ntt-approved-billing-read-1",
  "schema": "ntt-subscriptions-v1",
  "proration": "actual_days_exclusive_end"
}
```

The configured read endpoint returns a customer-scoped object:

```json
{
  "version": "billing-snapshot-17",
  "customer_id": "acme",
  "currency": "INR",
  "period_start": "2026-10-01",
  "period_end": "2026-11-01",
  "subscriptions": [
    {"id": "subscription-1", "external_line_id": "vm-app", "sku": "NTT-VM-G4x16",
     "unit": "VM / month", "quantity": 10, "unit_price": "500.00", "status": "active", "expires_at": null}
  ],
  "commitments": [
    {"id": "commitment-1", "subscription_id": "subscription-1", "quantity": 10,
     "starts_at": "2026-01-01", "expires_at": "2027-01-01"}
  ]
}
```

Recurring delta is released recurring value minus active subscription value. Initial-period proration uses actual days and an exclusive period end, with decimal arithmetic and final rounding to two decimals. Subscription expiry inside the period reduces the existing-state comparison over the remaining days. Reducing or changing a commitment that overlaps the remaining billing period blocks application of the result until Billing approves an amendment. A commitment expiring inside that period also blocks application until the post-expiry rate schedule is confirmed; the calculator does not invent an on-demand rate. The output is ex-tax; Billing remains responsible for final invoice tax, credits and collection. One-time release charges do not enter recurring true-up. The billing read contract and proration convention must be confirmed by NTT.

## Enterprise OIDC and workspace roles

The existing Auth.js OIDC provider verifies the ID token and checks state, PKCE and nonce. The callback requires exact issuer and subject, maps that pair to an already-provisioned user and organization, and intersects IdP groups with that user's application role. It never creates a user or assigns a role.

Auth.js replaces provider `id` during sign-in; the adapter therefore carries a separate server-resolved `provisionedUserId` into the signed session. The proxy constructs `X-NTT-Identity` from this signed session rather than accepting a browser header. On every NTT request, `identity.enforce_request` requires the internal-service secret, checks the current issuer/subject mapping and policy version, and intersects the verified groups with the current database-assigned workspace role. A client-requested working role still cannot differ from that provisioned role. Enterprise identities cannot use the walkthrough administrator role. Existing local walkthrough access is separate.

Configure the following through deployment secrets/configuration, consistently on the server and frontend where applicable:

- `ENTERPRISE_OIDC_ISSUER`: exact HTTPS issuer; absent means SSO is disabled.
- `ENTERPRISE_OIDC_CLIENT_ID` and `ENTERPRISE_OIDC_CLIENT_SECRET`: frontend server OIDC client credentials.
- `ENTERPRISE_OIDC_IDENTITIES`: JSON keyed by `issuer|subject`, with provisioned `userId` and `orgId`.
- `ENTERPRISE_OIDC_GROUP_POLICY`: NTT-confirmed JSON with issuer, version, confirmer, confirmation date and group mappings.

Example policy shape, requiring real NTT confirmation before use:

```json
{
  "issuer": "https://identity.example.com",
  "version": "ntt-policy-1",
  "confirmed_by": "NTT identity owner",
  "confirmed_at": "2026-10-08",
  "groups": {
    "solution-architects": {"application_roles": ["editor"], "workspace_roles": ["architect"]},
    "commercial-finance": {"application_roles": ["editor"], "workspace_roles": ["finance"]}
  }
}
```

A policy version change forces enterprise users to sign in again before NTT access. Group claims come from sign-in and are bounded to the verified ID token expiry, capped at one hour. An expired identity forces sign-in again. Immediate IdP group revocation and upstream session revocation still require the NTT identity team's agreed refresh/backchannel policy. Database workspace-role revocation is checked on each NTT request. Vault unsealing remains an operations task.

## Verification boundary

Focused tests exercise release hashes, unpriced blockers, independent graph lint, exact CPQ reconciliation, idempotent retries and partial acknowledgements, decimal billing/proration, commitment expiry, role intersection and forged proxy claims. A rollback-only PostgreSQL fixture verifies release/outbox atomicity and immutable snapshots. Stub transport tests do not establish that NTT Oracle CPQ, Billing or the NTT identity provider has been connected. Live acceptance requires their approved contracts and credentials.

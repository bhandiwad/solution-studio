# Builder baseline integration

Source: `server/services/ntt/data/builder_baseline.json`, supplied 2026-10-03. The Excel review copy was checked against the JSON for all 191 rule IDs and conditions/outcomes, 124 SKU identifiers and 66 parameter keys. Source files remain unchanged.

## Rule execution coverage

- All 191 source rules are imported into the versioned workspace rulebook with the original definition, severity, source, BoM impact, production-verification flag and referenced parameters.
- As of 2026-10-16, 186 source rules are eligible for execution; five VMware-only rules are excluded from the target path. Of these, 148 have named deterministic adapters, 15 use reference checks, 14 use manual reviews, five require customer confirmation and four are advisory. The adapter count includes partial coverage: 97 adapters retain explicit residual obligations. This is not full automation of all source clauses.
- Calculations cover capacity and placement, storage, network/security capacity, backup and DR, databases and application services, licensing quantities, managed services and commercial controls. Code-reviewed adapters consume typed inputs, graph relationships and pinned catalog units. Source formula text is never executed.
- Missing data remains unknown. Failed calculations cannot be attested away. A partial adapter may allow a role-scoped review only when all remaining obligations are explicitly identified as external evidence; approval clears that review gate while preserving the raw technical result.
- Rule changes invalidate prior quote approvals. Evidence signatures bind to the exact rule definition. Missing owners, expired/missing review dates and missing required policy sign-off prevent passing an imported rule.
- All 66 parameters are retained as source defaults. Supported calculator parameters are typed and range-checked. Deterministic calculations consume explicit solution facts; defaults do not silently replace missing sizing evidence.
- Authorized roles can add/edit/remove rules through Draft → Test → Publish. Changing an imported executable definition without a matching registered adapter removes its calculated status. Removal creates a new policy version; earlier versions retain the rule. Core Finance routing remains protected.

## Design inputs and review

Validation offers Technical checks, Missing inputs and Evidence review. Shared missing fields are deduplicated. Component profiles are keyed by graph node ID, so two databases can have different sizes and recovery requirements. Removing a component removes its profile. Ordered recovery steps retain their sequence; set-like choices are normalized.

The assistant receives a bounded vocabulary of relevant inputs and returns sparse typed changes. It may propose updates or explicit clearing for existing editable component profiles; the UI shows before/after values, and the saved revision changes only on Apply. Prices, roles, approvals, generated platform nodes and imported workload counts remain outside its authority.

Evidence is bound to the actor, authorized role, exact obligations, rule/evaluator versions, semantic design and expiry. It cannot establish missing architecture, capacity or catalog pricing. Design state and the proposal disclosure register are derived after evaluation. A diagram/proposal export is not a released quote. Quote validity is enforced by the release transaction and CPQ reconciliation path.

## SKU and dependency coverage

- All 124 templates retain null prices and original requires/includes/attributes/billing metadata.
- Exact dependencies expand recursively, deduplicating matching templates in the Primary site. Dependencies already in the same plan satisfy back-references; traversal is cycle bounded.
- Requires alternatives and wildcards without an existing/planned match remain explicit unresolved choices. Selecting a suitable template separately resolves the corresponding choice on reevaluation.
- New template lines are unpriced custom components with provisional quantity one, not approved purchasable units. Vendor/model placeholders need Product mapping. Adding a graph is a reviewed action and creates dependency edges.
- Unpriced lines block approval. The pricing response identifies unpriced nodes with null unit_price and complete=false; numeric totals cover priced lines only.

## Remaining integrations

Versioned NTT commercial catalog, regional availability, vendor configurations and license entitlements remain external inputs. Product mapping, ownership and contractual verification must be completed before quote approval. Heterogeneous container scheduling, complete resource-growth/traffic forecasts, compliance packs, generated alternative BoMs and some DR licensing comparisons still need richer models; those obligations remain visible instead of returning a placeholder pass.

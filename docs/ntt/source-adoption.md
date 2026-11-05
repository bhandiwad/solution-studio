# Supplied catalog and rule adoption — 8 October 2026

The supplied JSON is authoritative: 191 rules, 66 parameters and 124 SKU templates. The Excel review copy matches the JSON after normalizing nested parameter values and spreadsheet TBD cells. File hashes are recorded in `server/services/ntt/data/source_adoption.json`.

Rulebook version 9 replaces the previous 239-rule active library with the supplied 191. Previous versions remain stored. Authorized users can add, edit and remove rules through Rules & knowledge, including owners, review dates and parameter values. Publishing invalidates affected approvals. Four active reviews were reset; all 14 existing opportunity solutions and calculated prices were verified unchanged.

New opportunities use `NTT-SOURCE-2026-10-08`. The catalog page displays the supplied 124 templates instead of the earlier reference catalog. Every supplied rate, floor and reservation rate is absent; new lines are unpriced and cannot pass quote approval. Existing opportunities retain their historical pricebooks in `catalog_legacy.py`. Applying a chat proposal retains the opportunity's pricebook; commercial migration remains explicit.

Internal semantic aliases preserve the existing planning model. Public SKU codes use the supplied source codes. Existing TB planning quantities require Product confirmation before mapping to source GiB/TiB units; they are not silently reinterpreted. Dependency expansion reuses matching source SKUs and checks each site's dependencies separately. Alternative dependencies, wildcard configurations and missing product choices remain review tasks.

## Execution boundary

The source rule definitions, applicability, questions, formulas and parameter defaults are preserved. Importing a when/then definition does not execute arbitrary formula text: BKP-004 uses the retained-backup calculator, GOV-008 checks pricing completeness, and the remaining imported rules use applicability and evidence gates. Existing deterministic architecture checks remain application invariants. Imported ownership, contract verification and evidence requirements are not automatically satisfied.

The application's existing delegated discount threshold remains a separate control; the source's unspecified minimum margin is not invented. Catalog availability, licensing terms, rates and floors need approved commercial data before a real quote can be released.

## Verification

- 115 backend tests passed, including rollback-only database checks for adoption, editing, history and approvals.
- 11 frontend tests passed.
- TypeScript check and production build passed.
- Migration took a local rollback snapshot and verified historical solution contents and computed prices.

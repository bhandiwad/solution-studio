# AI audit and controlled improvement

## Delivered behavior

AI Audit is available to provisioned architects and workspace administrators. All
NTT generative paths use the shared harness: Design Together, Solution Assistant,
RFP extraction specialists, RFP Assistant and advisory architecture review.
The RFP coordinator is deterministic code and is excluded from model-call totals.

New executions retain per-call request, response and failure receipts in the
existing immutable, tenant/workspace-scoped harness event ledger. The receipts
include instructions, context, output contract, agent/model, token counters,
cache/reasoning token counts when supplied, duration and payload fingerprints.
Credential-like values are redacted. Provider private reasoning is not exposed.
Provider-reported usage and estimates are distinguished. Failed calls with no
usage receipt remain unknown; they are not reported as free or successful.
Historical runs are shown with their recorded usage and explicit capture limits.
No historical payloads or provider usage are reconstructed.

The architecture reviewer reads a saved revision and returns bounded findings
against actual component IDs. The server validates and records its response.
It cannot change a graph, price, role, approval or release. Deterministic gates
remain authoritative and a changed revision invalidates the review result.

## Price escalation

Finance can explicitly request Business Head acceptance of a discount or
below-floor price during review. The request records the exact pricing hash,
discount, affected lines and rationale. Finance review remains required. The
Business Head decision binds the reviewed design, rules and pricing and records
acceptance conditions. Missing catalog prices and invalid calculations cannot
be waived. NTT still needs to confirm its real delegation-of-authority policy;
this implementation does not invent a mandatory executive discount threshold.

## Proposed learning loop

This is a proposed next increment, not model training already delivered.

1. An architect selects a reviewed solution or correction for publication into
   the existing scoped Knowledge library. Preserve source, customer permissions,
   applicability, owner and expiry. Never publish a draft automatically.
2. Each AI proposal records the approved cases retrieved, the suggestions accepted
   or changed, and the eventual deterministic validation/reviewer outcome.
3. A quality dashboard compares acceptance rate, correction reasons, missed
   dependencies and time to approval by prompt/model/rule version. Token and
   latency receipts provide operational cost evidence.
4. Prompt, retrieval and rule changes run against a held-out regression set before
   approval and release. Include negative cases, customer isolation and commercial
   authority checks. Roll back regressions rather than rewarding plausible text.

Knowledge reuse can make suggestions more relevant without changing commercial
truth or granting authority. Fine-tuning would be a separate decision requiring
rights-cleared examples, an evaluation baseline and demonstrated benefit.

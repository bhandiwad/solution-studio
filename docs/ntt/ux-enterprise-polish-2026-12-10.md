# Enterprise UI/UX Polish — 10 December 2026

## Summary of improvements

1. **Compact deal workspace header (`studio.tsx`, `workflow-tracker.tsx`, `interface.css`)**
   - Collapsed 6–8 stacked chrome layers (~630px) into a unified 3-row header (~155px): identity/metadata/capacity chip + grouped secondary actions (`Context`, `Request Discount`, `Export Proposal`) + a single contextual primary action; embedded workflow status/owner/stage-age strip; and a single-row compact journey navigation + utility bar (`Cost Explorer`, `Design Tools`, `Assistant`).
   - Removed competing primary CTA buttons; clearly separated **Save Changes**, **Apply to Solution**, **Submit / Resubmit for Review**, and stakeholder **Approve / Return / Escalate** actions.
   - Kept role preview (`Preview as` in `workspace-navigation.tsx`) visually distinct from server-assigned authorization.

2. **Work-focused Opportunities (`launchpad.tsx`, `opportunity-list.tsx`)**
   - Converted the four entry options (`Design Together`, `Templates`, `VMware Migration`, `RFP Analyst`) into a compact horizontal 4-column strip so active opportunities and `My Work` fit above the fold.
   - Standardized table density, inline counts, pluralization (`+1 team`), and pricing labels: incomplete zero totals render **Unpriced** (`Catalog pricing pending`), partial totals render **Estimate incomplete** instead of implying `$0`.

3. **Design Together (`discovery.tsx`)**
   - Made **Design Conversation** the primary pane alongside **Proposed Update**, with **Shared Understanding** collapsed by default and toggleable.
   - Compact segmented mode switch for `Chat & Voice` vs `Import RVTools`; hid repeated introductory prompt once conversation starts (moving initial brief to a collapsible header disclosure).
   - Added explicit `Not yet applied` vs `Applied` status pills, before/after monthly cost delta card, and distinct styling for removals and unpriced items while preserving the propose-then-apply contract.

4. **Architecture canvas centerpiece (`canvas.tsx`, `relationship-edge.tsx`, `architecture-review.tsx`, `studio.tsx`)**
   - Collapsed five stacked toolbars into two compact rows (`Overview` / `Application Flow` / `Management` / `Source Networks` / `All Components` + site/link filters + `Add Component` / `Add Link`), bringing the full ReactFlow topology above the fold.
   - Distinguished `Primary` vs `DR · Recovery` nodes with explicit badges and purple border/surface tint; kept all nodes strictly bound to real solution graph data.
   - Added hover + selection edge labels in `relationship-edge.tsx` to eliminate static edge-label collisions, added a direct `Add Link` inspector drawer, and surfaced post-apply BoM discovery banner.
   - Separated deterministic validation blocker counts in the architecture footer from **Advisory only** AI Architecture Review observations.

5. **Explicit stakeholder review work (`reviews.tsx`, `review-journey.tsx`)**
   - Added a 4-bucket breakdown separating **Blocking checks**, **Pending approvals**, **Delivery & proposal conditions**, and **Informational / cleared & assumptions**, plus an explicit `Next after decision` handoff line.
   - Surfaced Finance's below-floor line table directly inside the Commercial Request panel and structured Business Head's specific price-exception metrics and rationale.

6. **BoM, Pricing & Cost Explorer (`bom-panel.tsx`, `cost-explorer.tsx`, `migration-panel.tsx`)**
   - Standardized BoM sticky table headers, right-aligned tabular numerals, currency headers, and explicit `Included` / `Unpriced` / `Estimate` / `Catalog rate` status pills.
   - Highlighted Cost Explorer baseline vs modified-assumption count, `Reset to Baseline` state, and explicit notice that what-if TCO changes do not modify the saved BoM or quote and are distinct from platform-licensing comparisons.
   - Added defensive partial-data guards in `migration-panel.tsx` (`BusinessCase`) so incomplete assessment payloads never crash rendering.

7. **Proposals (`proposal-panel.tsx`)**
   - Added explicit lifecycle stage pills distinguishing **Draft proposal**, **Approved proposal**, and **Released quote** in the proposal toolbar while keeping PDF/Word exports prominent and preserving the non-issued-quote draft disclaimer.

8. **Understandable AI Audit (`ai-audit.tsx`, `server/services/ntt/ai_audit.py`)**
   - Enriched AI Audit listings and detail responses with workspace-scoped deal, RFP, and customer names (with graceful fallback when absent).
   - Presented readable agent names, why each function ran, recorded outcome, delegated call sequence, duration, and recorded tokens upfront; grouped raw redacted payloads and digests under **Advanced details** without exposing secrets or private model reasoning.

9. **Rules, Context, Integrations & RFP Analyst (`rule-authoring.tsx`, `context-library.tsx`, `connections.tsx`, `rfp-analyst.tsx`)**
   - **Rules**: Added explicit **Draft mode** banner distinguishing draft authoring from active published policy versions, plus severity pills and owner/version metadata.
   - **Context**: Surfaced explicit `Organisation`, `Customer · <Name>`, and `This deal` scope badges, processing status pills, source filenames, and version indicators.
   - **Integrations**: Mapped connector state accurately to **Available**, **Configured**, **Tested**, **Connected**, and **Unhealthy**; added Owner, Last sync (from `/connections/snapshots`), Credentials, Contract status, and **Next action** callout.
   - **RFP Analyst**: Distinguished automated specialist extraction from human bid/compliance decisions with explicit per-clause source quotes and decision status badges.

## Verification performed

- **Manifest integrity**: `python3 scripts/verify_manifest.py` — **382 application files verified** (including new `client/tests/ntt/enterprise-ux.cjs`).
- **Frontend unit & component tests**: `node --test tests/ntt/*.cjs` — **180 passed, 0 failed** (176 existing + 4 new regression checks).
- **TypeScript check**: `tsc --noEmit` across `client/src/app/ntt/*.{ts,tsx}` — **0 errors**.
- **Backend regression check**: `pytest -q tests/ntt/test_ai_audit.py tests/ntt/test_review.py tests/ntt/test_topology.py tests/ntt/test_proposal_files.py` — **35 passed, 1 opt-in DB test skipped**.
- **Browser visual, interactive & responsive verification** (local Next.js preview harness against realistic multi-site DC+DR, unpriced draft, approved quote-ready, Finance review, Cost Explorer, AI Audit, and Integrations fixtures):
  - Verified desktop (`1440x900`), tablet (`768x1024`), and mobile (`390x844`) with zero page-level horizontal overflow.
  - Verified interactive chat proposal delta, Shared Understanding toggle, Architecture Add Component / Add Link drawers, Cost Explorer baseline modify/reset, and Finance working-role switch.

## Remaining limitations & boundaries

- Local UI verification ran against a realistic fixture API inside the locked AgentFabric frontend container rather than the authenticated Vercel/Oracle production environment (deployment and live customer-data mutations were intentionally out of scope).
- Full database-backed opt-in acceptance tests (`NTT_WALKTHROUGH_TEST=1`, `PLATFORM_DB_TEST=1`), physical Chrome microphone capture, and live Oracle CPQ / ServiceNow / SSO connectivity were not re-run in this UI-focused pass.
- On narrow mobile (`390px`), horizontal navigation strips (`Primary navigation` and `Solution progress`) rely on horizontal scroll inside their own containers so page width remains constrained to `390px`.

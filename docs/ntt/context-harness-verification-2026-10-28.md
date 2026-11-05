# Context, harness and RFP delegation — verification

28 October 2026. Extends the existing NTT Solution Studio. Accepted decisions remain in [working-agreements.md](working-agreements.md).

## Delivered behaviour

- **Knowledge** in the top navigation manages organisation and customer context. **Context** on every deal view and **Add context** in Design Together open the same scoped library. PDF (including local OCR), DOCX, XLSX, CSV and text retain page, paragraph or cell provenance. Documents are extracted into drafts, explicitly published, versioned, replaceable and archivable. Archived files are hidden by default.
- Organisation context is shared across deals in the NTT workspace. Customer context is retrieved only for that customer; deal context only for that deal. Existing workspace permissions and database row-level security apply. Organisation editing requires Architect/Product or administrator; customer/deal editing requires Sales/Architect or administrator.
- Publishing a file does not change an architecture, catalog price, executable rule or approval. Design proposals retain document versions and hashes. Changing the published source manifest blocks application of a stale proposal. Exports list the source documents used.
- All NTT generative calls enter the shared `pandita_harness.agent.runner.Runner` through the domain adapter: conversational design, solution advice, RFP extraction and RFP advice. Runs bind actor, workspace, subject, revision and context digest. They have bounded input/output, execution budgets, schemas and an audit ledger. Agents have no business-write tools.
- PDF/OCR and spreadsheet parsing remain in the context handler; transcription, retrieval, deterministic calculations, rules, diagram generation and business approvals remain services outside the generative harness.
- RFP analysis delegates to technical/serviceability, commercial/eligibility and legal/delivery specialists. Code consolidates their results. Analysis now returns promptly to the browser and processes bounded batches in background workers. Leases prevent duplicate execution; completed sections persist across reloads and failures. A process restart can require lease expiry and Resume; this is not an unattended durable queue for an entire RFP.
- Rules expose automated, partial, human-review and reference coverage. Authorised users can draft changes or retirement, test impact, and publish a current report. Only affected active designs reopen their reviews. Metadata changes remain part of rule versioning.
- Architecture generation respects explicit relationships and positions. Application groups distinguish app-to-database/service relationships; VLAN membership alone does not invent a dependency. Ambiguous relationships are surfaced. The same saved graph feeds the canvas, validation and exports.

## Verification performed

| Check | Result |
| --- | --- |
| Affected backend regression, including authenticated rule authoring | 53 passed; 3 separately opt-in live tests skipped in that run |
| Latest context/RFP regressions, including async progress, duplicate submission and aggregate limits | 28 passed; 3 live tests deliberately excluded |
| Selected frontend checks: architecture, RFP, rules, proposal download | 38 passed |
| Frontend TypeScript and production build | Passed |
| Real provider advice paths | Solution advice and RFP advice passed; saved design revision unchanged |
| Actual 85-VM workbook with live design model | Passed in 50.15 seconds: three published context scopes, propose/apply, refreshed migration assessment, all 85 workloads retained, Architect/Product/Delivery/Finance approvals, release, CPQ simulator reconciliation and duplicate-dispatch protection, PDF and DOCX exports |
| Supplied private-cloud RFP PDF | All 151 pages / 37 analysis sections processed; 2,833 extracted findings; handover passed with provenance and no fabricated approvals. Final recovery run reused 32 validated completed provider receipts and made five fresh section calls; 130.48 seconds, no further retries. This is not a fresh full-document latency benchmark. |
| Supplied migration RFP DOCX | One fresh section with three specialist calls, 57 findings, handover passed; 25.12 seconds, no retries |
| Local scanned PDF OCR | Actual OCR recognised the speech-independent scanned-text fixture; separate parser provenance checks passed |
| Proposal artifacts | PDF has 24 pages; source-context table on page 23. Word has 28 tables and one diagram image. All three source versions appear in both. PDF cover and source-context page visually inspected; Word structure inspected, not a native Word visual review. |

Counts above overlap and must not be added into a single unique-test total. RFP specialist results are analysis, not human acceptance of legal or commercial terms. Large PDFs take multiple model calls; progress and resume are the user-facing behaviour.

## Deployment and boundaries

The local NTT runtime uses `aurora_server:ntt-context-20261028` and `aurora_frontend:ntt-context-20261028` (frontend runtime alias `ntt-preview`). The additive backend Dockerfile includes the context parser, shared harness, OCR, the checksum-pinned D2 renderer, CairoSVG and ReportLab. `docker-compose.ntt-context.yml` layers onto the existing local configuration. NTT service code remains mounted through the existing development overlay.

Current tests found and corrected missing export dependencies, oversized duplicated design context, request clients tied to closed event loops, missing RFP execution scope, a single-call time budget applied to three specialists, and a single-analyst output limit applied to consolidated results.

The 85-VM acceptance uses isolated PostgreSQL schemas and real commits. Authentication/database routing, Temporal transport and secret storage are fixture-isolated; CPQ is a durable local simulator. It proves application ordering, permissions, calculations, approvals and reconciliation under that setup—not a live Oracle CPQ deployment, NTT SSO or external quote delivery. No customer quote was sent. Existing vendor/catalog/contract confirmations remain proposal conditions; unknowns were not turned into verified facts.

Context retrieval is bounded lexical ranking over published passages, not a new vector service or model training. OCR uses the installed English language pack. Upload caps and extraction notes remain explicit. Native microphone capture was not retested in this change.

Evidence: [acceptance artifacts](../../artifacts/ntt/context-release-20261028/) and [regression scenarios](regression-scenarios.md). Browser verification and final deployed runtime smoke checks are recorded below.


## Final deployed checks

- Backend reported healthy with the new runtime; shared harness, context handler, CairoSVG and ReportLab imported successfully; D2 reported v0.9.0.
- Browser reloaded the deployed workspace to the working-role control in 709 ms in one warm local sample. This is a smoke measurement, not a production load benchmark.
- Knowledge organisation/customer selection, upload and extracted preview, archive visibility, and deal-context entry from a non-chat view were exercised. “Use in Design Together” prefilled the prompt and did not send it. The verification draft was archived without publication; existing deal revisions were not changed by browser checks.
- Management-plane view showed control plane, workers, management hosts, infra nodes, DNS/certificates, administration, monitoring/logging and entitlements. Relationship generation and edit preservation were verified in the domain regressions.
- Rules showed 51 automated, 97 partial, 19 human-review and 24 reference rules; the separate five-row exclusion label now reads “outside target scope”. Add-rule editor exposed named owner, review date, scope, evaluator, evidence and draft controls; it was closed without saving. Actual publish impact was verified in isolated authenticated HTTP tests.
- No browser console errors were reported in the final reload/navigation check. The user's original tab was left untouched; refresh it to load the new frontend.

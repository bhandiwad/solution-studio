# Solution Studio regression scenarios

Select cases affected by the change. These are existing entry points, not claims of current passing results or full browser coverage. Backend names are under `server/tests/ntt/`; frontend names under `client/tests/ntt/`.

The November review adds `test_security_review.py` for account binding, export/research authorization, price-floor redaction and multipart limits; `test_document_review.py` for dimensionless/sparse spreadsheets, bounded processing, stale retries and split-RFP attribution; and a measured 85-workload history regression in `test_read_performance.py`. See the application repository's review report for current execution results.

| Path | Existing entry points | Observable outcome |
| --- | --- | --- |
| 10 VMs, 1 TB, backup, no DR | `test_explicit_requirements.py`, `test_planning_defaults.py`, `test_conversation_profiles.py` | Ten VMs; disclosed default size; no invented DB/DR; settled questions stop repeating. |
| 12 RHEL 9 application VMs, DC/DR, RPO 15 and RTO 60 minutes | `test_chat_dpc_scope.py` | Explicit quantity and objectives survive compilation; full-size assumed DR; one bundled HA firewall pair per site; exclusions and repeat compilation preserved. |
| AI Audit and advisory judge | `test_ai_audit.py` | Actual ledger receipts, role isolation, provider versus estimated usage, failures, redaction and revision-bound advisory results. |
| 30 VMs, PostgreSQL/Kafka, Palo Alto HA, DMZ | `test_inventory_capacity.py`, `test_design_journey.py`, `test_dpc_dependencies.py` | Quantities and named products survive; dependencies/gaps have actions/owners; coherent traffic flow. |
| Two H100, 1 TB, no HA | `test_explicit_requirements.py`, `test_conversation.py` | Explicit scope preserved; any incompatibility is specific/actionable, not generic failure or silent substitution. |
| RVTools then continued chat | `test_intake.py`, `test_intake_metadata.py`, `test_v04_intake_flow.py` | Counts/sizes/provenance retained; vNetwork, vDatastore/vDisk and vLicense interpreted correctly; zero VMware target SKUs. |
| Legacy and mixed licensing | `test_source_licensing.py`, `test_source_license_allocation.py`, `test_licensing_benefit.py` | Correct units, separate renewal alternatives, no overlapping bundle costs or forced positive savings. |
| Diagram/DR edits | `test_topology.py`, `test_diagram_overview.py`, `architecture.cjs` | Management/backup, actual DR workloads, environment/network groups; readable labels/connections. |
| Choices and chat timeout | `guided-decisions.cjs`, `design-decisions.cjs`, `errors.cjs` | Choices advance; spinner/retry work; input/history persist; migration intent exposes assessment. |
| Submit/discount/role handover | `test_review.py`, `test_review_tasks.py`, `test_tracking.py`, `review-preparation.cjs`, `workflow-tracking.cjs` | Button performs action, named owner sees decision, relevant roles reach work, revisions clear stale approvals. |
| Scoped context and AI | `test_context_journey.py`, opt-in `NTT_LIVE_ADVICE_TEST` | Organisation/customer/deal isolation; draft versus published versions; stale proposal rejection; page/cell/OCR provenance; read-only advice uses the harness. |
| Rule publication impact | `test_rule_drafts.py` | Current impact preview, role restrictions, immutable history and only affected active reviews reopened. |
| RFP to reviewed design | `test_rfp.py`, `rfp.cjs` | Private-cloud/migration clauses and quantities retained, reviewed handover, no automatic legal acceptance. `NTT_LIVE_RFP_TEST=1` checks both supplied files with three recorded specialist delegations per section. Background submission must return promptly, reject duplicate execution, retain progress on failure and preserve the combined specialist output within its aggregate limit. |
| Release/proposal | `test_release_integrations.py`, `test_proposal_files.py`, `commercial-documents.cjs` | Totals reconcile; rendered PDF/Word readable; release before CPQ; mismatch blocks readiness; export is not sending. |
| Slow/large workspace | `test_read_performance.py`, `test_snapshot_summary.py`, `workspace-loader.cjs`, `workspace-shell.cjs` | Measure actual load/navigation/rendering at realistic size; avoid repeated full recalculation. |
| Voice | `voice-audio.cjs` plus physical browser/device | Permission, moving meter, capture, transcription and editable result; sample WAV only verifies provider. |

## Fixture and full acceptance boundaries

- Context examples and agent attribution: `test_agent_contributions.py` and `rfp-live.cjs` verify customer-scoped RFP upload/deduplication/handover, actual dispatch before attribution, citation rejection, empty-state rendering and brief-based retrieval. Run the configured provider against the Meridian planning profile to inspect real context influence; unit fixtures alone do not prove it.

- Sanitized fixtures: `server/tests/ntt/fixtures/rvtools_42_workloads.json`, `rvtools_85_workloads.json`, `rvtools_110_workloads.json`. They do not replace parsing actual XLSX when intake changes.
- Full workbook paths: `test_85_walkthrough_acceptance.py`, `test_large_estate_acceptance.py`, `test_walkthrough_acceptance.py`. Read setup before execution: the opt-in fixture creates isolated PostgreSQL schemas/roles and real commits. Use an appropriate test database, not unrelated live tenants.
- `NTT_WALKTHROUGH_TEST`, `NTT_85_WORKBOOK`, `NTT_LARGE_ESTATE_WORKBOOK` are scenario-specific inputs. Verify required variables and file paths; a skipped test is not passed. Never expose credentials in commands/logs.
- User workbooks were supplied in Downloads. Check the current file contents; a filename or earlier expected count is not evidence.

## Proportional execution

Use the project's configured runtime. Backend modules import `services`; use the server directory or existing Python-path setup. Frontend `.cjs` tests use Node's test runner/client dependencies. From `client`, `node --test tests/ntt/review-preparation.cjs` checks a helper contract, not the browser flow.

Before claiming a full walkthrough, exercise relevant input/import → preview → apply → edit/reload → assessment/architecture → BoM → discount/reviews → proposal → authorized release/reconciliation. Keep simulation distinct from customer systems; do not send externally just to finish a test.

Record current scenarios, results and unverified boundaries. Add a focused assertion to the existing suite when a recurring defect lacks coverage; don't create another test framework merely for this guidance.

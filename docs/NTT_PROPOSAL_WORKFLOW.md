# Proposal workflow and review ownership

The proposal tracker uses saved workflow decisions and release records. It does
not infer approval from a generated document, an export, or an assistant response.

| State | Meaning | Next responsibility |
| --- | --- | --- |
| Draft | Requirements or design are being prepared. | Sales / Architect prepares and submits the revision. |
| Changes requested | A reviewer returned the proposal. | Sales / Architect addresses the recorded reason and resubmits. |
| In review | One or more required decisions remain open. | Each named reviewer resolves their actions and records a decision. |
| Approved | Required reviews are complete. | Sales / Architect releases the approved revision, subject to current release checks. |
| CPQ pending | A release exists and CPQ reconciliation is outstanding. | Sales / Architect completes reconciliation. |
| Release blocked | CPQ failed, mismatched, or is not configured. | The responsible team resolves the reported integration issue and reconciles again. |
| Quote ready | The current, unexpired release reconciles with CPQ. | Sales can use the released quote. This does not mean it was sent to the customer. |
| Expired | The released quote's validity period elapsed. | Sales / Architect reopens review, then reviews and releases a new valid revision. |

Architecture, Product, Delivery and any required Finance reviews run in parallel.
A Business Head exception is an additional scoped decision, not a replacement
for missing prices, mandatory calculations or release checks.

## Ownership and clocks

- An unclaimed review belongs to an explicit role queue and displays
  **Unassigned**. A role name is not presented as an individual.
- An eligible reviewer can claim work. Assignment uses provisioned workspace
  members and server permissions; it does not grant a role or broaden access.
- Assignment changes retain the prior owner and interval in the audit history.
  They do not alter the solution revision or approve the proposal.
- Proposal age begins at its original creation record. It is independent of
  saves, reassignment, submission and returns.
- State age measures the current state interval. Individual wait measures the
  current assignment interval; role wait measures the current review request.
- Returning a proposal stops its live review queues. Resubmission or reopened
  evidence starts a fresh review interval. Historical decisions remain visible.
- Missing historical timestamps remain unknown. No arbitrary review SLA or
  overdue threshold is implied by elapsed time.

The opportunity list, review queue and open proposal share the same server
tracking model. Review controls continue to enforce the current role, assignee,
revision and review cycle. Detailed validation remains on the detail/release
paths; the opportunity list uses compact, batched tracking projections.

Reopening an expired or superseded approved proposal creates a new revision and
clears its approvals while retaining the design and evidence. The old release
and its history remain immutable. An unchanged expired release cannot become
current merely by retrying CPQ.

## Verification, 16 October 2026

- 141 frontend tests and 88 focused backend tests passed. Backend coverage
  includes PostgreSQL/HTTP assignment, membership, independence, concurrent
  assignment, return, reopening, release and expiry scenarios.
- The production frontend build passed TypeScript validation and was deployed
  with the API changes. No database migration was required.
- Browser verification used the saved 24-VM proposal without changing its design,
  owners or decisions. The administrator's queue and badge agreed; four parallel
  queues showed elapsed time; the next action opened Architect review; the
  assignment selector listed the provisioned eligible workspace member.
- Observed local browser times: workspace reload 928 ms, review queue 354 ms,
  proposal tracker 747 ms, and reviewer-role navigation 744 ms. These single
  local observations are not production percentile guarantees.
- No browser warnings or errors were recorded during these checks. Screenshots
  and browser measurements are saved under `outputs/ntt-workflow-tracking/`.

## Named walkthrough reviewers and standard planning defaults

The local workspace has an explicitly provisioned review directory: Arjun Mehta
(Sales), Priya Sharma (Architect), Rohan Desai (Product), Neha Iyer (Delivery),
Kavita Rao (Finance), and Vikram Shah (Business Head). These are workspace personas,
not authentication users. They have no credentials or SSO mapping. New submissions
and Business Head requests use the provisioned role owner. The existing workspace
administrator can perform their actions; audit decisions retain the authenticated
actor and the assigned persona. Administrators cannot impersonate real assigned
reviewers. Other organizations do not receive this directory automatically.

`setup_ntt_reviewers.py` provisions the directory and policy owners with a quarterly
review due date. It retains an input backup, recompiles pending designs through
normal service calls, and resubmits changed revisions without approving them.
It never invents contract sign-off, vendor references or production certification.

New designs and recompilation apply disclosed, editable defaults for unrequested
optional services, standard service classification, NTT managed operations,
backup-only recovery and quote validity. Application scope covers listed services;
it does not claim that RVTools discovers installed applications. An explicit
incomplete inventory keeps discovery open. Requested services, explicit facts and
existing evidence are preserved. Changed design inputs invalidate prior approvals.

Review cards group underlying findings by responsible role and decision area.
Every finding remains accessible and continues to gate approval. The submission
summary shows the decision areas instead of presenting each policy as a customer
question. Contract and catalog policy maintenance remains a shared owner task.

Verification on 16 October 2026: 519 focused backend tests and 141 frontend tests
passed; the production build passed full TypeScript checks. Both active proposals
were refreshed and assigned: 24 imported workloads retained with open checks
reduced from 98 to 41; 85 imported workloads retained with open checks reduced from
103 to 44. Each has 13 role-specific decision groups. No quote was approved,
released or sent during this change.

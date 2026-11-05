# Migration business case

Research and implementation notes, 15 October 2026.

## Product pattern

The assessment leads with **licensing benefit**. At the user's direction, hardware, storage, backup, connectivity and operations are assumed equivalent on the two sides and excluded from the savings calculation. Their actual prices remain in the target BoM. This is a platform subscription comparison, not total cost of ownership or investment ROI.

A planning estimate is useful before technical due diligence is complete. It does not establish compatibility, contractual savings or permission to release a quote.

| Reference | Relevant pattern | Solution Studio adaptation |
| --- | --- | --- |
| [AWS Transform assessments](https://docs.aws.amazon.com/transform/latest/userguide/transform-app-assessments.html) | Inventory review, configurable migration scenarios, side-by-side comparisons and interactive refinement | Preserve imported inventory; compare alternative source licensing baselines; make assumptions editable |
| [Azure Migrate business case](https://learn.microsoft.com/en-us/azure/migrate/concepts-business-case-calculation?view=migrate) | Executive overview, category-level TCO, multi-year costs, visible modeling assumptions and separate readiness assessments | Show annual source and target costs, period cost difference, migration investment and cost categories; keep readiness separate |
| [Google Cloud Quick TCO Estimator](https://docs.cloud.google.com/migration-center/docs/quick_tco_estimator) | Summary, technical and pricing breakdowns; annual and five-year comparisons; hardware life, DC cost, labor and migration assumptions | Use an initial planning profile, a period selector and progressive disclosure of calculation inputs |
| [Google Cloud cost estimation overview](https://docs.cloud.google.com/migration-center/docs/estimate/overview) | Quick estimates use default assumptions that users can replace | Missing economic inputs can be estimated with visible provenance instead of blocking the initial business case |

These references informed the earlier full-TCO workflow. The current default deliberately narrows the comparison to platform licensing; it does not adopt their infrastructure cost models. They do not supply NTT-approved rates, guaranteed savings or validated customer costs. No advertised cloud savings percentage is used as an input.

## Licensing comparison

- Source: one VMware baseline, VVF or VCF, priced from confirmed source physical cores and the selected reference rate.
- Target: OVE, ACM and Portworx per eligible node; AAP per guest VM, at the supplied list planning rates. Workload and management hosts both count as configured by the DPC model.
- Retained source subscriptions remain a cost after migration. Full retirement at renewal is an explicit planning assumption; partial migration conservatively retains source subscriptions unless the user provides a different supported scope.
- Other infrastructure and operating costs are assumed equal, not free. Guest OS, application, database and security licence differences are not inferred from bundled service prices; they are held outside this platform comparison.
- One-time migration and implementation costs are excluded. The screen therefore shows licensing savings and annual cost reduction, without a payback period or an investment ROI percentage.
- The target comparison uses list subscription rates. A requested quote discount does not change it. The full BoM still includes all equipment, subscriptions and services, with its own pricing and approval state.

The server calculates `annual savings = source licensing − target licensing − retained source licensing`. Period savings multiply the published annual amounts, rounded to currency precision, over three or five years, with flat prices and scope. Unknown source cores, missing FX or unresolved subscription pricing must not become a zero-cost line or positive savings claim. Pricing defaults do not approve a quote or clear a technical finding.

For the 42-workload sample, the target subscription basis is five physical nodes and 42 AAP guest VMs: OVE $12,500 + ACM $9,000 + Portworx $8,500 + AAP $8,400 = **$38,400/year**. Logical control-plane and infrastructure VMs do not become extra physical subscription nodes. Each displayed line carries its currency; planning FX converts both the headline and the component lines using the same policy.

## Calculation boundaries

- The source estate and its original evidence remain immutable. Physical-core discrepancies still require an authorized correction; a cost default cannot resolve them.
- Defaults are versioned planning inputs. User-entered costs take precedence. Derived values must be recalculated from the current inventory and pricebook, not saved as if the customer supplied them.
- Target subscription counts come from the server-calculated candidate. Platform subscriptions and included guest allocations are counted once. The full BoM and its proposed discount remain separate from the list-price licensing comparison.
- VVF and VCF are alternative baselines, not additive licenses. Public source prices retain their original currency and reference. Planning FX is distinct from an observed market exchange rate.
- Whole-estate retirement is a planning scenario, not evidence that a contract can be canceled immediately. A partial migration must not assume the entire source license or physical infrastructure bill disappears.
- In the retained full-TCO engine, annualized hardware costs are economic costs, not an invoice schedule, depreciation schedule, discounted cash-flow model or guaranteed cash saving.
- Only the retained full-TCO engine includes migration investment in period cost and calculates payback where defined. Its results are not used in the licensing dashboard. Negative licence savings remain a licence cost increase; they are never clamped to zero.
- Unpriced or unmapped target services remain visible. A preliminary model cannot make such lines quote-ready.
- Technical review remains independent: mapped capacity, OS/application support, migration method, residency and recovery. No-DR scope means backup/restore review; it does not imply a second site.
- Quote release, approval authority and CPQ reconciliation are unchanged.

## Review experience

The default view shows the selected source baseline, annual source and target subscriptions, annual cost reduction and three-/five-year licensing savings. Subscription details, calculation scope and technical review are expandable. Source prices, FX and retirement assumptions remain editable. The previous full-TCO cost cards and non-licensing cost inputs are not part of the primary assessment view.

## Retained full-TCO calculation

The full-TCO engine remains available for legacy API requests. The current UI requests `comparison_scope: platform_licensing`, which does not calculate whole-solution TCO or validate hidden infrastructure cost inputs. Infrastructure costs must not leak into licensing savings, and their incompleteness must not hide a complete platform licence comparison. The following profile documents the separate legacy calculations.

`migration-economics-2026-10-15-v1` uses the following USD assumptions. These are editable scenario inputs chosen for the application, not market quotations, NTT catalogue facts or cloud-provider defaults.

| Input | Default | Basis |
| --- | ---: | --- |
| Source host, annualized | $6,600/year | $16,000 acquisition over four years, $800 maintenance and $1,800 facilities per year |
| Source compute when host inventory is absent | $180/VM/year | Economic allowance only; cannot establish physical cores or licensing |
| Source storage | $240/TB/year | Allocated capacity; no inferred utilization reduction |
| Source network and security | $360/VM/year | Infrastructure allocation |
| Source backup | $180/TB/year | Backup allowance; no assumed source DR site |
| Source infrastructure operations | $600/VM/year | Application and business staff excluded |
| Migration | $5,000 + $350/VM + $150/TB | Enablement, workload migration and short coexistence allowance |
| Planning currency conversion | EUR 1 = USD 1.10; USD 1 = INR 84 | Sensitivity inputs, not current exchange rates |

An explicit category-level annual cost overrides the derived category estimate. The target BoM supplies NTT costs, including the proposed discount. Its planning prices and any requested discount remain subject to the existing Product/Finance process. Source software licensing uses inventory and the applicable reference rates; it does not infer entitlement or portability. Unsupported cost scope and unpriced services remain visible.

The projection assumes steady capacity and no inflation, tax benefit, discount-rate benefit or speculative productivity saving. Compare three and five years without silently assuming a contract has been renewed for that entire period.

## Licensing validation

Automated validation: 404 backend tests (including rollback-only PostgreSQL checks), 60 frontend tests and TypeScript validation passed. Coverage includes currency reconciliation, three-/five-year server projections, retained source obligations, unknown cores, unavailable target comparisons and independence from non-licensing cost overrides or target quote discounts. The database test verifies that the comparison scope is persisted and previewing does not apply or release the design.

For the 42-workload sample with 336 confirmed source physical cores, EUR→USD 1.10 planning FX and no retained source subscription after planned retirement:

| Platform licensing (USD) | VVF baseline | VCF baseline |
| --- | ---: | ---: |
| Source annual subscriptions | $71,240.40 | $133,883.90 |
| Target annual subscriptions | $38,400.00 | $38,400.00 |
| Annual savings | $32,840.40 | $95,483.90 |
| Annual reduction | 46.10% | 71.32% |
| Three-year savings | $98,521.20 | $286,451.70 |
| Five-year savings | $164,202.00 | $477,419.50 |

The refreshed local UI was verified with both baselines and both comparison periods, including the subscription breakdown, actual FX and retirement assumptions. The saved opportunity remained revision 6 in review with 42 workloads. The candidate BoM remained $18,201.05/month with its previously requested 5% discount, and quote readiness stayed false. No architecture was applied or quote released during this check. Screenshot: [licensing benefit](../../artifacts/ntt/migration-licensing-benefit.jpg).

## Earlier full-TCO validation

The following results document the previous full-TCO view. They are not the current licensing-only benefit and are retained here to explain the scope change.

The running local UI was exercised with the 42-workload RVTools estate, 336 confirmed source physical cores, three workload hosts, two management hosts and no DR. The target includes the requested 5% discount. The opportunity stayed at revision 6, in review, with 42 workloads; calculating economics did not apply a design or release a quote.

| Annualized planning result (USD) | VVF baseline | VCF baseline |
| --- | ---: | ---: |
| Source annual cost | $187,842.93 | $250,486.44 |
| Target annual BoM | $218,412.60 | $218,412.60 |
| One-time migration allowance | $22,142.33 | $22,142.33 |
| Three-year net benefit / (cost increase) | ($113,851.33) | $74,079.18 |
| Five-year net benefit / (cost increase) | ($174,990.67) | $138,226.85 |
| Modeled payback | Not reached | 8.28 months |

The UI was checked for both baselines and the five-year projection. Changing source operations from $600 to $700/VM/year increased the source annual estimate by $4,200 and improved the three-year comparison by $12,600; the default was then restored. Target BoM cost remained unchanged. Saved assessment restoration and grouped technical review were also checked. All 42 workloads had mapped capacity; technical review remained pending.

Automated validation: 389 backend tests, including rollback-only PostgreSQL tests; 59 frontend tests; TypeScript validation. Commercial application/database licenses that are not inventoried remain outside the modeled scope, as stated in the UI's cost coverage section.

## Cost Explorer — 16 October 2026

The primary assessment still shows platform licensing benefit. The separate **Cost Explorer** opens from the workspace toolbar. It adds source/target annual cost categories, custom monthly/annual/one-time items, migration cost, annual escalation, one-to-ten-year projections, named scenarios and comparison charts. The default keeps other recurring costs comparable, honoring the licensing-first assumption; inventory estimates are an explicit alternative.

All amounts are calculated by the server. This is an annualized economic model, not an invoice, cash-flow forecast, approved price or investment ROI. Unknown costs stay unknown; an explicit zero is allowed. Retained source obligations remain in the target comparison. Target costs use the saved candidate BoM and requested discount; the licensing dashboard continues to use list planning subscriptions. Scenario edits do not alter the saved design, catalogue, approvals or assessment. Saved scenarios are audit events scoped to the authorized organization, workspace, opportunity and exact revision. Old-revision scenarios are not presented as current comparisons.

`vLicense` now supplies the installed source product evidence. In the sample it reports vSphere Enterprise Plus and vCenter Standard; VVF/VCF are therefore labelled renewal comparisons, never confirmed current spend. Detailed import results and guest lifecycle policy are recorded in [RVTools source metadata and guest OS review](rvtools-metadata-and-guest-support.md).

BoM presentation groups the server-priced lines under Compute, Storage, Network, Security, Platform & Licences, Backup & DR, Managed Services and other applicable categories. Included guest allocations do not add a second compute charge. Draft proposal export covers requirements, architecture, categorized commercials, proposed service targets, managed responsibilities, transition, exclusions, legal/commercial confirmations and open reviews. Public NTT service documents inform the structure; their regional or product-specific SLAs are not adopted as approved India DPC contract terms.

### Fresh sample walkthrough

The `Acme estate modernization` opportunity was created from the supplied workbook, preserving the older in-review opportunity. Its assessment keeps source clusters separate: six worker hosts and two management hosts. This differs from the earlier consolidated three-worker-host scenario above; the two results must not be compared as identical target designs.

With 336 confirmed physical source cores, the VVF renewal scenario is $71,240.40/year and target platform subscriptions are $56,400/year, giving $44,521.20 over three years. The saved candidate BoM is $23,610.35/month with the requested 5% discount. The separate Cost Explorer's comparable-other-costs baseline gives $52,981.20 over three years because it uses that candidate discount. Adding $300/month of target connectivity changes the benefit to $42,181.20, an exact $10,800 reduction. Both scenarios were saved and restored through the UI; licensing-only results, prices and approvals were unchanged by scenario edits.

The architecture retains 42 workloads, separates production/nonproduction/templates, exposes the management plane and six source networks, and provides storage and licence evidence drawers. Generated application ingress excludes VM templates. Templates remain in capacity and protection scope; this change does not silently retire their allocation. Proposal export uses a compact server-rendered architecture with node membership and every original relationship retained in its service schedule.

Final validation: **471 backend tests**, including rollback-only authenticated/database checks, **79 frontend tests**, and TypeScript validation passed. The live browser walkthrough reached saved revision 6 after import, assessment, architecture rebuild, save, reload and successful reassessment. The 77-node graph, source fingerprint and $23,610.35 monthly BoM were preserved. Both cost scenarios were saved against that revision. The downloaded HTML proposal was inspected in the browser: cover, rendered architecture, categorized commercials and managed-service responsibilities; no quote was released. [Proposal artifact](../../artifacts/ntt/NTT-Acme-estate-modernization-proposal.html).

The walkthrough exposed and fixed two save regressions: the old 200 KB request cap rejected the approximately 530 KB imported design, and browser JSON converted four whole-valued licence capacities from floats to integers. Opportunity mutations now have a bounded 4 MiB limit, and canvas saves retain the exact trusted server-owned metadata after validation. The affected test opportunity's source representation was restored from its verified prior preview in an audited revision; strict source-fingerprint validation remains enforced.

# Source licence pricing references

Version: `source-licence-prices-2026-10-16-v1`.

These references preserve the existing estate and support explicit planning comparisons. They do not create VMware target SKUs or establish contracted purchase or renewal offers. Customer contracts and invoices take precedence. Unsupported products, including vSphere Essentials, remain unmapped.

| Legacy product | Historical one-time acquisition | Historical annual Production SnS | Licence unit |
| --- | ---: | ---: | --- |
| vSphere 8 Enterprise Plus | USD 3,950 | USD 988 | Per legacy CPU licence |
| vSphere 8 Standard | USD 1,095 | EUR 353.22 | Per legacy CPU licence |
| vCenter Server 8 Standard | USD 6,175 | EUR 1,536.28 | Per instance |

The `replacement_rate` field stores historical acquisition value for reference. It is not a current replacement offer. Acquisition value is separate from recurring support and must not be counted as annual migration savings.

## Sources and dates

- **Acquisition:** [Dell EMC NASPO ValuePoint pricebook](https://www.delltechnologies.com/asset/en-us/products/multi-product/legal-pricing/nvp-mnwnc-109-price-list-3rd-party-2023-03.pdf), effective **3 April 2023** (`4/3/2023` in the US document). The `VS8-STD-C`, `VS8-EPL-C`, and `VCS8-STD-C` rows contain the USD list references above. The [same document under Dell's German locale](https://www.delltechnologies.com/asset/de-de/products/multi-product/legal-pricing/nvp-mnwnc-109-price-list-3rd-party-2023-03.pdf) also exposes the Enterprise Plus row. The indexed primary document was readable during research; direct PDF download returned HTTP 403. These values are not a refreshed price feed.
- **Enterprise Plus support:** [Central Arkansas Water board packet](https://www.carkw.com/site/assets/files/2467/03-16-2023_packet.pdf), page 15, supplier quote dated **1 February 2023**: `VS8-EPL-P-SSS-C`, USD 988 list per processor for one year. The price is also recorded in the [Spokane 6 February 2023 procurement packet](https://static.spokanecity.org/documents/citycouncil/current-agendas/2023/02/city-council-current-agenda-2023-02-06.pdf). This is a historical supplier list reference in a public procurement record.
- **Standard and vCenter support:** [VMware-authored quote in the Czech government contract registry](https://smlouvy.gov.cz/smlouva/soubor/31997491/P%C5%99%C3%ADloha%20k%20DO-7856-2023-OKT.pdf), dated **1 June 2023**, pages 2–4. Annual list values are EUR 353.22 for `VS8-STD-P-SSS-C` and EUR 1,536.28 for `VCS8-STD-P-SSS-C`; coverage is **2 October 2023–1 October 2024**. These are regional historical references, not inferred global USD prices.
- **Perpetual entitlement:** the [March 2023 VMware Product Guide](https://www.vmware.com/docs/vmware-product-guide-march-2023), section 1.4, limits a legacy processor licence to 32 physical cores per CPU. The June 2023 vSphere guide distinguishes these licences from per-core term subscriptions. [Broadcom's compatibility note](https://knowledge.broadcom.com/external/article/383540) confirms per-CPU keys exist for vSphere 8; version 8 alone does not establish a subscription.
- **Support availability:** [Broadcom's December 2023 announcement](https://www.broadcom.com/company/news/articles/cloud/vmware-by-broadcom-business-transformation) ended perpetual SnS renewals while honoring active contracts. [Broadcom's perpetual licence clarification](https://knowledge.broadcom.com/external/article/429208) distinguishes continuing software-use rights from the separate support contract. `Never` in licence expiry does not prove ongoing support.
- **Bundles:** [Broadcom KB 319282](https://knowledge.broadcom.com/external/article/319282) includes vCenter Server Standard in VVF and VCF. Do not add its standalone cost again without evidence of separately paid scope.

## Forward subscription comparison

The [July 2026 Broadcom 9.1 upgrade guide](https://www.vmware.com/docs/vmware-vsphere-foundation-feature-comparison), pages 19–21, maps Enterprise Plus to VVF and broader NSX/advanced-management stacks to VCF. VVF is the default planning comparison; VCF is a separate alternative. This is not a universal mandatory renewal: Broadcom also publishes a [standalone Enterprise Plus subscription](https://ftpdocs.broadcom.com/cadocs/0/VMware_vSphere_Enterprise_Plus_SPD_February2026.pdf). The customer's agreement and renewal quote determine the actual offer.

The June 2026 [VVF](https://ftpdocs.broadcom.com/cadocs/0/VVF_SPD_June2026.pdf) and [VCF](https://ftpdocs.broadcom.com/cadocs/0/VCF_SPD_June2026.pdf) product descriptions define per-physical-core subscriptions, a 16-core minimum per processor, and included vCenter. Count physical cores, including BIOS-disabled cores under those terms; never use hardware threads, VM vCPUs, or a legacy CPU-entitlement multiplier as physical inventory. These customer-source comparison rights are not evidence for NTT hosted-cloud entitlements.

## Calculation policy

1. Preserve the exact product, metric, total entitlement, used quantity, expiry, source row and notes. A legacy Enterprise Plus CPU-licence inventory with vCenter Standard remains immutable source evidence. Forward-looking comparisons resolve this legacy model to separate VVF and VCF per-core renewal scenarios; they do not rewrite the imported licences or combine both renewal alternatives.
2. Imported total entitlement seeds the **assumed maintained quantity**. It does not prove the customer paid support on every licence. Used quantity stays separate. Unused perpetual licences can be unsupported; support quantity and expiry need their own evidence. This implementation preserves imported quantities; it does not provide per-line quantity or legacy contract-rate editing.
3. For physical-capacity checks, legacy CPU licence demand is the sum of `ceil(physical cores per CPU / 32)` across occupied sockets. Keep this calculated requirement distinct from purchased entitlement. vCPU and hardware threads are not physical cores.
4. For the detected legacy Enterprise Plus and vCenter model, future recurring comparison uses VVF or VCF subscription estimates on resolved physical host cores, including the per-CPU minimum. Historical support and acquisition values remain evidence only and do not enter future savings. Other imported products retain their matched pricing behavior. No contract renewal, product eligibility or contractual saving is inferred.
5. Retain native currencies and explicit FX provenance. Do not relabel EUR values as USD or infer a support percentage from acquisition price.
6. Mixed VVF/VCF rows can contain spare entitlements or overlapping scope. A licence total greater than discovered physical cores is a discrepancy to resolve, not proof of invalid licensing. Reconcile explicit `vCluster` licence products, disjoint host membership, cluster core totals and the `vLicense` quantities before combining the planning baseline. Missing, duplicate or inconsistent allocations require quantity evidence. Workbook notes alone cannot clear this check. A matched allocation is reported evidence, not verified physical inventory or a contract audit.
7. vCenter defaults to assumed bundle coverage, visible as included. A separate-maintenance switch plus quantity evidence adds its historical support estimate. A vSAN row explicitly reporting included VCF entitlement stays included; an independent unpriced vSAN product remains unresolved. Assumed coverage is not approved entitlement evidence.

## Application flow and validation

New assessments default to **Imported licences**. Recognized legacy Enterprise Plus plus vCenter inventory automatically produces **VVF renewal** and **VCF renewal** alternatives, with VVF shown first. Modern subscription inventory retains its actual reported products and allocations. Renewal-rate overrides apply to renewal scenarios, including the automatic legacy comparison. The legacy inventory is an evidence-only drawer; modern source licence BoMs retain subscription costs. Cost Explorer uses the same effective renewal baseline. Source licences never enter the NTT target BoM.

The 42-VM sample reports 16 Enterprise Plus CPU licences (12 used) and one vCenter instance. Those records identify the legacy model; they do not provide a per-core renewal quantity. Resolved physical host cores drive the VVF/VCF forward comparison, with vCenter included in the bundle. Historical annual support of USD 17,497.91 and acquisition value of USD 69,375 at the disclosed EUR/USD 1.10 reference remain outside future savings. No positive benefit is forced.

The 85-VM sample reports VVF 288 total/used cores and VCF 224 total/168 used cores, plus included vSAN and vCenter rows. Provisional annual line estimates sum to USD 150,319.14. The aggregate source baseline and savings remain unresolved until the separate maintained pools are confirmed. Reported host cores remain 288 with a CPU-model discrepancy; neither licence quantities nor user confirmation silently corrects the physical inventory. Source datastore capacity is not substituted for VM disk allocation, and missing vNetwork/vDisk sheets do not create invented relationships.

The 110-VM sample adds an explicit `License Model` column to `vCluster`: production has VCF on four hosts and 240 reported cores; nonproduction has VVF on three hosts and 96 reported cores. Host membership and reported subscription quantities match these separate clusters. The source BoM can therefore combine the planning licence costs without a manual overlap override. CPU-model conflicts remain separate, and missing network/disk sheets still do not create invented relationships.

Automated coverage exercises all three sanitized workbook fixtures, mixed bundle quantities, structured cluster allocation, retained obligations, explicit retirement, missing prices/metrics, separate vCenter scope, historical purchase exclusion, immutable source snapshots, alternative renewals and Cost Explorer parity. Browser validation uses the supplied XLSX through upload, preview, assessment and target design application.

This module supplies references only. The server's source-licence model controls mapping, quantity assumptions, calculation and completeness; approval and quote release remain separate.

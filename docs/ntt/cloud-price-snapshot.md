# Pinned public cloud costs and RVTools intake

Version `public-cloud-2026-10-08-v1` is a bounded public-cost snapshot. It contains 12 Linux on-demand VM sizes, captured from official provider sources on 8 October 2026. The application reads these local files during design and quote checks; it performs no price lookup over the network during calculation.

| Provider | Pinned region | Sizes | Source |
| --- | --- | --- | --- |
| AWS | Mumbai, `ap-south-1` | `m6i.large`, `m6i.xlarge`, `m6i.2xlarge`, `m6i.4xlarge` | Official AWS EC2 published pricing feed; source publication 7 October 2026 |
| Azure | `centralindia` | `Standard_D2s_v5`, `Standard_D4s_v5`, `Standard_D8s_v5`, `Standard_D16s_v5` | [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices); [Dsv5 size specifications](https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/general-purpose/dsv5-series) |
| GCP | Mumbai, `asia-south1` | `e2-standard-2`, `e2-standard-4`, `e2-standard-8`, `e2-standard-16` | [Official general-purpose VM pricing](https://cloud.google.com/products/compute/pricing/general-purpose), Mumbai hourly table |

The exact retrieval URLs, retrieved timestamps, original source SHA-256 hashes and selected source records are stored under `server/services/ntt/data/cloud_prices/`. The manifest pins the normalized snapshot content hash. Loading a changed file fails the integrity check. Every calculated cost carries the snapshot version and hash.

Rates are USD per instance-hour. Monthly estimates explicitly assume 730 hours. Calculations use decimal arithmetic and round each line to two decimal places. The snapshot does not include an exchange rate, selling price, margin floor, commitment or reservation price. All catalog adapters retain `price: null` and `floor: null`; a public infrastructure cost does not make a line commercially approved or a quote ready.

No rate is inferred for another region, guest operating system, tenancy or purchase option. Windows workloads remain unmapped because the snapshot is Linux only. If a workload's OS is unknown, the proposed compute fit discloses the Linux-only cost assumption and still needs commercial review. Storage, egress, backup, OS subscriptions, managed services and taxes need their own approved mappings. The NTT catalog remains unpriced until NTT provides its commercial data.

## Refresh procedure

1. Capture the official source response and retrieval time. Select exact region, OS, tenancy, purchase option and unit; exclude Spot, low-priority and Windows rates from this Linux on-demand set.
2. Keep the selected evidence records and original response SHA-256. Verify CPU and memory against the provider's specification.
3. Write a new snapshot version and manifest hash. Preserve earlier snapshots for designs that already reference them.
4. Run `test_cloud_price.py` and `test_v04_intake_flow.py`, review the commercial mappings, and only then change the default version. Existing opportunities must be explicitly repriced or migrated.

## Inventory boundary

RVTools import accepts `.xlsx` only, with a 10 MB upload limit, an 80 MB expanded archive limit, 1,000 archive entries and 10,000 rows per inventory sheet. Macros, encrypted archives, XML entity declarations and malformed paths are rejected. Formula cells are never evaluated; a formula in an allowed field becomes a visible missing-data issue.

The `vInfo` column allow-list retains name, vCPU, RAM, guest OS, power state, site and cluster label. Explicit disk GiB fields are retained; otherwise `vDisk` capacity is summed for each uniquely named workload. MiB values are divided by 1,024. Duplicate names or an invalid disk value prevent a guessed disk total. Source platform objects, licence columns and prices cannot become nodes or catalog entries.

Preview is separate from apply. Workload records are persisted on the server and apply is tied to the opportunity revision. The graph applies at most 150 workloads per opportunity so management and recovery nodes remain within graph limits; larger workbooks require separate batches. Missing data remains visible through target sizing and review, and importing an inventory cannot grant approval or release a quote.

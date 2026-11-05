# RVTools source metadata and guest OS review

Validated 16 October 2026 against `RVTools_export_sample.xlsx`. Extends [migration assessment](migration-implementation.md) without changing target pricing or release authority.

## Source inventory

The importer preserves generic workload identity and source evidence in the immutable source estate. New metadata is fingerprinted on import; existing baselines are not silently rewritten.

| Source | Retained data | Boundary |
| --- | --- | --- |
| `vInfo` | Environment, original environment label, folder, site and cluster label | Explicit environment/annotation takes precedence over folder, cluster and name inference. A template in a production cluster remains a template. |
| `vNetwork` | Each NIC's label, network name, connected state and VLAN identifier/range | Rows join by workload name and available site/cluster. Ambiguous matches remain issues. Explicit VLAN columns take precedence; a number extracted from `VLAN110-App` is labelled `assumed`, with `network_name` provenance. Source attachment does not approve target firewall policy. |
| `vDatastore` and `vDisk` | Datastore capacity, provisioned, in-use and free GiB; individual disk allocations and datastore references | Shared datastore capacity is counted once. Workload allocations, datastore provisioned space and used space remain different measures. No utilization-based target sizing or storage price is inferred. |
| `vLicense` | Product name, capacity metric, total/used capacity and expiry | An exact allow-list excludes licence keys. Source products never create VMware target nodes or SKUs. Installed editions and perpetual expiry labels do not establish current subscription rights, renewal cost or transferable entitlements. |

Formula cells are not evaluated. Existing workbook size, expanded ZIP, row and column limits remain enforced. Networks and storage attachments survive generic workload/manual-baseline round trips; prices, roles and approvals cannot enter through these fields.

## Exact sample results

- **42 workloads:** 170 vCPU, 420 GiB RAM, 15,164 GiB allocated disk; 39 powered on and 3 powered off. Source CPU evidence is unchanged: 672 reported cores require the separately recorded correction to 336 physical cores; 672 is the thread count.
- **Environments:** 28 production, 12 nonproduction, 2 templates. Cluster labels contain 30 production-cluster and 12 nonproduction-cluster workloads; environment classification is deliberately separate.
- **Networks:** 42 NICs; `VLAN100-Web` 4, `VLAN110-App` 15, `VLAN120-DB` 3, `VLAN10-Mgmt` 8, `VLAN200-Dev` 4 and `VLAN210-Test` 8. This export has no separate VLAN column, so the useful numeric VLAN labels retain name-derived provenance.
- **Storage:** 69 VM disks reference four shared datastores. Capacity is 45,056 GiB, provisioned space 15,584 GiB, reported in-use space 9,656.865234375 GiB and free space 35,399.134765625 GiB. The 420 GiB difference between datastore provisioned space and VM disk allocations is not silently reconciled.
- **Installed licences:** vSphere 8 Enterprise Plus reports 16 total/12 used `cpuPackage` units; vCenter Server 8 Standard reports 1/1 `server` unit. Both report expiry `Never`. The source subscription remains unknown: VVF/VCF amounts are renewal comparison scenarios, not observed current spend. Package units do not determine physical cores.

## Guest support policy

`guest-os-support-2026-10-16-v1` pins lifecycle and target support evidence. The sample yields **22 assumed supported**, **9 lifecycle reviews** and **11 version clarifications**:

| Outcome | Sample workloads |
| --- | --- |
| Assumed supported | RHEL 8: 3; RHEL 9: 6; Windows Server 2019: 6; Windows Server 2022: 7 |
| Lifecycle review | Windows Server 2016: 3, approaching its January 2027 support end; Windows Server 2012: 4; CentOS 7: 2 |
| Specific version needed | Ubuntu without release: 5; SLES 15 without service pack: 6 |

Support assumptions require a maintained x86-64 guest, valid subscriptions and a compatible supported target release. They are not application, driver or vendor certification. Explicit supported/unsupported evidence takes precedence. Remaining application, migration, residency and backup/DR reviews stay pending; no cost or OS assumption releases a quote. Hyperscalers require their own image and licensing mapping.

Sources: [Red Hat guest support matrix](https://access.redhat.com/articles/4234591), [RHEL lifecycle](https://access.redhat.com/support/policy/updates/errata), [Windows Server 2016](https://learn.microsoft.com/en-us/lifecycle/products/windows-server-2016), [Windows Server 2012](https://learn.microsoft.com/en-us/lifecycle/products/windows-server-2012), [SUSE lifecycle](https://www.suse.com/lifecycle/), [Ubuntu releases](https://ubuntu.com/about/release-cycle), [CentOS lifecycle](https://www.centos.org/centos-linux/).

## Regression coverage

`test_intake_metadata.py` covers environment precedence, multiple NICs, VLAN provenance, formula handling, cross-site identity, shared storage counting, source licence key exclusion and the exact sample totals. `test_guest_os_policy.py` covers supported assumptions, legacy/unknown versions, manual evidence precedence and separate application reviews. Together with existing intake and migration tests, 96 focused backend checks passed; the final 35 metadata/readiness checks and six input-validation checks also passed. All 22 `migration.cjs` frontend checks passed, including assumed/review/version labels and the distinction between installed legacy licences and renewal scenarios.

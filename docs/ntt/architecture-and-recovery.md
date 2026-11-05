# Application topology and recovery scope

The architecture planner proposes typed traffic, dependency, logging, backup and replication edges. For the loan application, ingress follows Internet → firewall → load balancer → application → PostgreSQL, with a firewall → partner DMZ → load balancer branch. Kafka service and VM hosting are distinct, linked by Runs on. Application, database and broker volumes connect to storage.

The Architecture screen provides primary, recovery and both-site views, plus traffic/storage, data protection and all-relationship layers. Build flow & DR plan is a preview against the current saved revision. It explicitly replaces connections; Save changes persists the reviewed draft with the normal revision/audit and approval-reset behavior. Later chat revisions reconcile generated links while retaining manually authored connections.

Recovery nodes reference primary nodes through recovery_of. Every proposed service has a persisted recovery_plan entry with include/exclude/pending, hot/warm/cold/unknown and a rationale. New recovery capacity is an unpriced scope item, not an invented quantity of hosts or VMs. Existing unambiguous recovery inventory can be linked without duplication. Scope exclusions remove counterparts and their links; unexplained exclusions and unknown standby modes remain review blockers.

Diagram connections express design intent. They do not prove availability, RPO, RTO, bandwidth, capacity or vendor support. RTO, replication lag, failover sequencing, licensing, service pricing and recovery tests still require evidence. Unpriced recovery lines remain visible in the BoM and block quote approval.

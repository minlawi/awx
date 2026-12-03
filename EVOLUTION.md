# Architecture Evolution: Problems Solved, Improvements & Limitations

This guide tracks how the project grew from **Task 2 to Task 21**. For each step, it explains **what problem was solved**, **what improved**, and **what limitations remain**.

> **Note:** **Task 1** (installing AWX on K3s) is the starting baseline, so comparisons begin at **Task 2**.

## Quick Summary

| Task | Milestone | Problem Solved | Key Improvement |
| :--- | :--- | :--- | :--- |
| **2** | GitHub SSH Key + Auto-Sync | Manual playbook uploads and outdated runs | Read-only SSH Deploy Key with automatic Git sync |
| **3** | Live Cisco Run + Custom EE | Legacy Cisco IOS SSH handshake errors | Custom Execution Environment fixes SSH compatibility |
| **4** | TARANAC (TACACS+) Direct SSH | Managing local passwords on every router | Centralized router login and command logging |
| **5** | AWX Jobs via TACACS+ | Automation changes were not logged in TACACS+ | Every Ansible command is audited in TARANAC |
| **6** | GitHub Webhooks + `ngrok` | Manual job clicks in the AWX UI | Jobs run automatically on `git push` |
| **7** | Self-Hosted Runner + Actions | Public `ngrok` exposure and noisy triggers | LAN-only triggers using a least-privilege local bot token |
| **8** | Git-Backed Source of Truth | Manual AWX inventory edits and hardcoded playbooks | Git-tracked inventory (`hosts.ini`, `group_vars`, `host_vars`) |
| **9** | Juniper Junos + Multi-Vendor EE | Cisco-only automation | Supports Cisco (SSH) and Juniper (NETCONF) in one custom EE |
| **10** | Master `site.yml` + Dynamic Tags | Creating a new AWX template for every feature | One master template runs only the tags for changed files |
| **11** | LLDAP + TARANAC Sync | Managing local users inside TARANAC | Centralized directory users and automatic offboarding |
| **12** | Vault LDAP Rotation + AWX Lookup | Static passwords stored in AWX | Auto-rotates LDAP passwords every 24h; AWX fetches them live |
| **13** | OPA (Conftest) Policy Gate | Bad IPv4 syntax, `/32` masks, or duplicate IPs reaching routers | Validates IPv4, `/32` masks, and `hosts.ini` uniqueness before AWX runs |
| **14** | Vault GitHub App Tokens | Static SSH Deploy Keys in AWX and GitHub | Mints 1-hour read-only HTTPS tokens on demand |
| **15** | 3-Node Vault Raft Cluster | Single-pod Vault point of failure | 3-node HA Raft cluster with automatic leader election |
| **16** | Vault Monitoring (Grafana `25314`) | Manual CLI checks for sealed Vault pods | Live Prometheus + Grafana dashboard with persistent storage |
| **17** | Centralized LDAP Admin Sign-In | Separate local admin passwords across 4 UIs | Unified LLDAP login for Vault, AWX, TARANAC, and Grafana |
| **18** | AWX Monitoring (Grafana `12609`) | Checking the AWX UI manually for job status | Live AWX job and capacity metrics via read-only token |
| **19** | Router Monitoring (SNMPv3) & Slack Alerts | No visibility into live routers or proactive outage alerts | Encrypted SNMPv3 (`authPriv`) metrics, NOC dashboard & Alertmanager Slack alerts |
| **20** | Automated Break-Glass Failover & CI Optimization | Outages halted automation; overlapping pushes could collide | Parallel probes, `concurrency` queueing, tag-grouped `--limit`, Slack cards & 4/4 failover tests |
| **21** | Centralized Syslog (Vector + Loki) | Checking router logs manually via SSH; strict parser drops | Real-time Cisco & Juniper syslog in Grafana with 24h auto-retention |

---

## Step-by-Step Breakdown

### Task 2: GitHub SSH Key & Project Auto-Sync
* **Problem Solved:** Removed manual file transfers to AWX and stopped outdated playbooks from running.
* **Key Improvement:** Uses a read-only `ed25519` Deploy Key scoped to one repo, with **Update Revision on Launch** enabled.
* **Limitation:** No live routers are configured yet.

### Task 3: Live Cisco Run & Custom Execution Environment
* **Problem Solved:** Proved end-to-end automation on EVE-NG Cisco routers and fixed legacy SSH errors (`no acceptable kex algorithm`).
* **Key Improvement:** Bundled vendor collections and SSH settings into a reusable Custom Execution Environment (EE).
* **Limitation:** Uses static local router passwords with no per-user audit trail.

### Task 4: TARANAC (TACACS+) Direct SSH
* **Problem Solved:** Replaced per-device local password management with centralized AAA in TARANAC (keeping `local` fallback on routers).
* **Key Improvement:** Centralizes login, privilege level 15 authorization, and command logging for human SSH sessions.
* **Limitation:** AWX still uses local router credentials.

### Task 5: AWX Jobs via TACACS+
* **Problem Solved:** Unified human and automation authentication under TARANAC.
* **Key Improvement:** Every Ansible configuration command is logged in TARANAC's AAA accounting logs.
* **Limitation:** Jobs still have to be launched manually in AWX.

### Task 6: GitHub Webhooks with `ngrok`
* **Problem Solved:** Removed manual UI clicks by launching AWX jobs automatically on `git push`.
* **Key Improvement:** Enabled event-driven GitOps automation.
* **Limitations:** Exposes AWX (`:32000`) to the public internet, free `ngrok` URLs reset on restart, and webhooks fire even on doc-only commits.

### Task 7: Self-Hosted Runner & Selective GitHub Actions
* **Problem Solved:** Removed `ngrok` and stopped unrelated commits from triggering AWX.
* **Key Improvement:** Runs on the AWX VM over outbound HTTPS, calls AWX strictly over the private LAN, and uses a least-privilege local `github-actions-bot` token stored in GitHub Secrets.
* **Limitation:** Inventory is still managed manually in AWX and values are hardcoded in playbooks.

### Task 8: Modular Git-Backed Source of Truth
* **Problem Solved:** Moved hosts and variables out of AWX and playbooks into Git (`inventory/hosts.ini`, `group_vars/`, `host_vars/`).
* **Key Improvement:** Full Git history, Pull Request reviews, and fast rollbacks via `git revert`.
* **Limitation:** Supports Cisco IOS only, and each new feature needs its own AWX template and CI rule.

### Task 9: Juniper Junos & Multi-Vendor Custom EE
* **Problem Solved:** Added Juniper Junos (NETCONF via `juniper.device`) alongside Cisco IOS (SSH).
* **Key Improvement:** One unified inventory layout and one pre-built local EE image (`Pull: Never`) for both vendors.
* **Limitation:** Adding more features still creates too many AWX Job Templates.

### Task 10: Master `site.yml` & Dynamic Tag-Based CI/CD
* **Problem Solved:** Eliminated template sprawl by routing all features through one `site.yml` file and one master AWX template (`Master-Network-Deploy`).
* **Key Improvement:** GitHub Actions reads `git diff`, extracts changed feature names as Ansible tags, and runs only what changed. Adding new features requires zero CI or AWX edits.
* **Limitation:** Router users are still managed locally inside TARANAC.

### Task 11: LLDAP Directory & TARANAC Sync
* **Problem Solved:** Replaced manual user management in TARANAC with centralized accounts in **LLDAP** on K3s.
* **Key Improvement:** Uses a read-only bind account (`taranac_bind`), syncs only the `netadmins` group, and automatically revokes router access when a user is removed from LLDAP.
* **Limitations:** AWX still stores a static LDAP password *(fixed in Task 12)*, and lab LDAP runs over plain `ldap://`.

### Task 12: Vault Automated Password Rotation & Runtime Lookup
* **Problem Solved:** Removed static passwords from AWX and automated 24-hour password rotation in LLDAP.
* **Key Improvement:** AWX fetches the live password at job runtime via a scoped Vault AppRole (`API v1`). Separation of duties keeps `vault_bind` (password rotation) isolated from `awx` (router logins), with real-time Vault audit logs.
* **Limitations (Lab Trade-offs):** Uses plain HTTP (`:30820`) and a root-only cron script for auto-unseal instead of TLS and Cloud KMS.

### Task 13: Open Policy Agent (Conftest) CI/CD Gate
* **Problem Solved:** Stopped typos—like invalid IPv4 syntax, duplicate loopback/host IPs, or non-`/32` Router-ID masks—from reaching live routers.
* **Key Improvement:** Checks `policies/loopback.rego` across all inventory YAML files and `inventory/hosts.ini` before calling AWX, aborting bad pushes automatically.
* **Limitations:** Policies live in the same repo (production should protect them with `CODEOWNERS`), and manual AWX UI launches bypass the GitHub Actions gate.

### Task 14: Ephemeral GitHub App Tokens via Vault
* **Problem Solved:** Removed permanent GitHub SSH Deploy Keys from normal AWX operations.
* **Key Improvement:** Vault mints fresh 1-hour, read-only HTTPS tokens (`ghs_...`) on demand using an isolated AppRole (`awx-github-vault-approle`), completely separate from the LDAP AppRole.
* **Limitation:** The GitHub App `.pem` signing key stored in Vault should be rotated periodically in production.

### Task 15: 3-Node Vault Raft Cluster
* **Problem Solved:** Removed the single-pod Vault point of failure by migrating from `file` storage to a 3-node HA Raft `StatefulSet` with zero data loss.
* **Key Improvement:** Automatic Raft leader election, data replication across 3 PVCs, online snapshots, and a cluster-aware auto-unseal script (`flock`).
* **Limitation:** All 3 pods run on one K3s VM (protects against pod failures, not a full host failure).

### Task 16: Vault Monitoring (Prometheus & Grafana)
* **Problem Solved:** Replaced manual CLI checks with live monitoring of Vault seal status, active leader, leases, and API health.
* **Key Improvement:** Deployed `kube-prometheus-stack` with a `1Gi` Grafana PVC, disk-safe Prometheus retention (`5d` / `2GB`), and Grafana Dashboard **`25314`**.
* **Limitation:** Metrics scrape over internal HTTP *(Alertmanager Slack alerts are added in Task 19)*.

### Task 17: Centralized LDAP Sign-In for Admin UIs
* **Problem Solved:** Replaced separate local admin passwords and daily Vault root token usage across **Vault**, **AWX**, **TARANAC**, and **Grafana**.
* **Key Improvement:** Each UI uses its own read-only LLDAP bind account and dedicated admin group, keeping human UI access isolated from router automation (`netadmins`) and the local CI/CD bot.
* **Limitation:** Lab LDAP binds run over plain `ldap://` instead of `ldaps://`.

### Task 18: AWX Monitoring (Prometheus & Grafana)
* **Problem Solved:** Eliminated manual checks in the AWX UI for failed jobs, queues, and capacity limits.
* **Key Improvement:** Uses a local read-only `System Auditor` token in a Kubernetes `Secret` (resilient to LLDAP outages), an `awx-metrics` `ServiceMonitor`, and Grafana Dashboard **`12609`**.
* **Limitation:** The AWX Read token is static and does not auto-rotate.

### Task 19: Multi-Vendor Router Monitoring (SNMPv3) & Slack Alerting
* **Problem Solved:** Added live visibility into Cisco (`CR1`, `CR2`) and Juniper (`JR1`) uptime, traffic, interface errors, and BGP/OSPF peers, plus proactive outage notifications.
* **Key Improvement:** Uses encrypted **SNMPv3 (`authPriv` SHA/AES-128)** stored in a K8s `Secret`, combines `if_mib` with a lightweight `routing_mib` `ConfigMap`, displays health on a custom **Network Devices (SNMPv3)** Grafana dashboard, and routes `PrometheusRule` alerts (`SNMPTargetDown`, `VaultPodSealed`, `VaultClusterQuorumLow`, `AWXServiceDown`, `AWXJobFailed`) to **Slack** via Alertmanager (`slack-webhook` K8s Secret).
* **Limitation:** Loki log-based alerts (e.g., break-glass logins) are not configured yet *(Syslog/Loki aggregation is added in Task 21)*.

### Task 20: Automated Break-Glass Failover & CI/CD Optimization
* **Problem Solved:** Kept network automation running when Vault, TARANAC, or LLDAP goes offline, fixed router auth deadlocks where local credentials were rejected while TARANAC stayed online, and hardened CI against overlapping pushes and slow sequential checks.
* **Key Improvement:**
  * **Optimized Dual-Lane CI/CD:** Updated `.github/workflows/trigger-awx.yml` with `concurrency` queueing (`cancel-in-progress: false`), parallel Vault/TARANAC/LLDAP health probes, unified AWX polling with timeouts, conditional inventory sync, tag-grouped `--limit` launches, and direct Slack job completion cards across the Primary (`master_job_template`) and Break-Glass (`breakglass_job_template`) lanes.
  * **Cisco IOS (`CR1`/`CR2`):** Added dedicated local-only `line vty 4` (`rotary 1`, TCP `2222`) restricted by ACL `BREAKGLASS-AWX-ONLY` (`192.168.50.243`), triggered via `cisco_breakglass_ssh_port: 2222`.
  * **Juniper Junos (`JR1`):** Set `authentication-order [ tacplus password ]` so Junos falls through to the local `admin` password when TARANAC is online but rejects break-glass credentials.
  * **Fully Verified:** Passed all 4 outage test cases (Full outage, Vault down, LLDAP down, and TARANAC down).
* **Limitations (Future Hardening):**
  * Break-glass relies on a static SSH Deploy Key and static local router password stored in AWX (should be rotated periodically and paired with failover alerts in production).
  * Sharing `master_inventory` requires GitHub Actions to orchestrate syncs via API; splitting into a dedicated `breakglass_inventory` would let AWX handle syncs natively.
  * `BREAKGLASS-AWX-ONLY` permits the K3s node IP (shared via SNAT by all pods on that node), and Junos `authentication-order [ tacplus password ]` allows local `admin` password fallback even while TARANAC is online—pair both with Loki login alerting.
  * **Control-Plane TLS Roadmap:** For production beyond the lab, enable TLS on Vault (`https://`), `ldaps://` (`30636`) for LLDAP, HTTPS Ingress for AWX/Grafana, and RFC 5425 TLS syslog for Vector.

### Task 21: Centralized Network Syslog with Vector & Grafana Loki
* **Problem Solved:** Eliminated the need to SSH into individual routers to check interface flaps, BGP resets, or AWX login events, while preventing non-standard Cisco IOS syslog headers from being dropped by strict parsers and protecting limited lab disk space.
* **Key Improvement:**
  * **Lightweight Loki Storage:** Deployed Grafana Loki in `SingleBinary` mode with a `1Gi` PVC and the Compactor enabled for automatic **24-hour log retention**.
  * **Smart Parsing with Vector:** Deployed Vector on NodePort `30514` (`externalTrafficPolicy: Local`) with VRL rules that extract Cisco IOS hostnames, parse Juniper RFC 5424 structured syslog, and tag logs by `vendor` (`cisco_ios` vs. `juniper_junos`).
  * **Clean Router Audit Trails:** Enabled Cisco IOS SSH login and config-archive syslog (`login on-success/failure log`, `archive log config`) to capture AWX runs, and scoped Junos remote syslog to `any notice`, `authorization info`, and `change-log info` while keeping `interactive-commands` local.
  * **Unified Grafana Dashboard:** Built side-by-side Cisco and Juniper Logs panels formatted with `device=<hostname>` on every line.
* **Limitations (Lab Trade-offs):**
  * Syslog traffic runs over unencrypted UDP/TCP on the private lab LAN (production should use TLS syslog / RFC 5425).
  * Log retention is capped at 24 hours due to the 38GB lab root partition, and no log-based Alertmanager alerts are configured yet.

---

> [← Back to Project Overview](./README.md)
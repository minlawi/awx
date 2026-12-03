# Multi-Vendor Network Automation CI/CD Pipeline

This project automates configuration updates for **Cisco IOS** and **Juniper Junos** routers using a GitOps workflow. Whenever changes are pushed to GitHub, a local runner checks the configuration against policy rules, detects which features changed, and triggers **Ansible AWX** to update only those features.

It also includes an automated **break-glass failover lane** so network automation keeps running even if Vault, TARANAC (TACACS+), or LLDAP goes offline, plus full-stack metrics and centralized syslog visibility in Grafana.

### Key Features
* **GitOps & Selective Execution:** Uses Git as the single source of truth and runs only the Ansible tags for modified files.
* **Policy-as-Code Gate:** Validates inventory variables with Open Policy Agent (Conftest) before any change reaches a live router.
* **Centralized Identity & Secrets:** Uses LLDAP + TARANAC for router AAA and admin UI logins, with HashiCorp Vault (3-node Raft cluster) for 24-hour password rotation and 1-hour GitHub App tokens.
* **Automated Break-Glass Failover:** Probes Vault, TARANAC, and LLDAP on every run and automatically switches to local break-glass credentials during an outage.
* **Full-Stack Monitoring & Syslog:** Tracks Vault, AWX, and Cisco/Juniper routers (via SNMPv3) with Prometheus and Grafana, and collects real-time router syslog (including AWX login and config audit trails) using Vector and Grafana Loki with automatic 24-hour log retention.

> **Note:** This project was built from scratch for learning purposes and is not intended for direct production use. Hopefully, it gives you a clear starting point for your own lab!

---

## Tech Stack & Prerequisites

| Category | Component | Details |
| :--- | :--- | :--- |
| **Control Node** | Ubuntu VM & K3s | Hosts **Ansible AWX** (NodePort `32000`), **LLDAP**, **HashiCorp Vault (3-node Raft)**, **Prometheus + Grafana**, **Loki + Vector**, and a local **GitHub Self-Hosted Runner** |
| **CI/CD & Git** | GitHub Actions | Syncs private repo via ephemeral 1-hour GitHub App tokens from Vault (with SSH Deploy Key fallback) and triggers AWX using a least-privilege `github-actions-bot` token |
| **Policy-as-Code** | OPA (Conftest) | Evaluates Rego rules (`policies/loopback.rego`) against `inventory/` before launching AWX jobs |
| **Network Lab** | EVE-NG Routers | Virtual **Cisco IOS** (SSH + break-glass SSH on TCP `2222`) and **Juniper Junos** (NETCONF / SSH) routers with L3 reachability to AWX |
| **Identity & AAA** | TARANAC & LLDAP | Centralized LDAP-backed TACACS+ for router logins, plus unified LLDAP sign-in for Vault, AWX, TARANAC, and Grafana |
| **Secrets** | HashiCorp Vault | 3-node Raft `StatefulSet` on K3s with LDAP Secrets Engine (24h password rotation), GitHub Secrets Plugin, and LDAP Admin Auth |
| **Break-Glass** | Dual-Lane Failover | Health probes route jobs between `master_job_template` and `breakglass_job_template`, backed by Cisco IOS `line vty 4` (`rotary 1`, port `2222`, ACL restricted to `192.168.50.243`) and Junos `[ tacplus password ]` |
| **Monitoring** | Prometheus & Grafana | Scrapes **Vault** (Dashboard `25314`), **AWX** (Dashboard `12609`), and **Cisco/Juniper routers** via `prometheus-snmp-exporter` over SNMPv3 (`authPriv` SHA/AES-128) |
| **Logging** | Vector & Grafana Loki | Collects UDP/TCP syslog on NodePort `30514`, parses Cisco IOS and Juniper Junos headers in VRL, and stores logs in Loki (`SingleBinary`, `1Gi` PVC) with automatic 24-hour retention |

---

## Architecture Topology
![Multi-Vendor Network Automation Topology](./assests/architecture.png)

## Project Notes
[![View Notes on Excalidraw](https://img.shields.io/badge/Project_Notes-Excalidraw-6965DB?style=for-the-badge&logo=excalidraw&logoColor=white)](https://app.excalidraw.com/s/1GkvF5YK7dJ/8NU2mcP2T52)

---

## Project Milestones & Progress

1. [Installed Ansible AWX on K3s](./SETUP.md#1-install-ansible-awx-on-k3s) – **Completed**
2. [Configured GitHub SSH authentication and AWX project auto-sync](./SETUP.md#2-github-ssh-authentication--awx-project-auto-sync) – **Completed**
3. [Ran initial playbooks manually in AWX using local router credentials](./SETUP.md#3-run-playbook-manually-using-target-device-local-credentials) – **Completed**
4. [Set up TARANAC (TACACS+) and verified direct SSH login to routers](./SETUP.md#4-configure-taranac-tacacs-and-verify-direct-ssh-authentication) – **Completed**
5. [Verified AWX Job Template authentication via TARANAC](./SETUP.md#5-verify-awx-job-template-authentication-via-tacacs) – **Completed**
6. [Configured GitHub Webhooks with an ngrok tunnel to trigger AWX on push](./SETUP.md#6-configure-github-webhooks-with-ngrok-https-tunnel) – **Completed**
7. [Deployed a local GitHub self-hosted runner for LAN-based selective CI/CD triggering](./SETUP.md#7-deploy-github-self-hosted-runner-and-configure-selective-github-actions-cicd) – **Completed**
8. [Migrated to a modular Git-backed inventory (`hosts.ini`, `group_vars`, `host_vars`)](./SETUP.md#8-migrate-to-modular-git-backed-source-of-truth) – **Completed**
9. [Added Juniper Junos support (`juniper.device`) and built a custom Execution Environment](./SETUP.md#9-multi-vendor-support-juniper-junos-and-custom-execution-environment) – **Completed**
10. [Refactored playbooks under `site.yml` with dynamic tag-based CI/CD triggering](./SETUP.md#10-refactor-to-master-siteyml-and-dynamic-tag-based-cicd) – **Completed**
11. [Deployed LLDAP on K3s and integrated it with TARANAC for directory-backed AAA](./SETUP.md#11-integrate-lldap-with-taranac-for-directory-backed-aaa) – **Completed**
12. [Automated 24-hour LLDAP password rotation and runtime lookup with HashiCorp Vault](./SETUP.md#12-automated-credential-rotation-and-runtime-lookup-with-hashicorp-vault) – **Completed**
13. [Added an OPA (Conftest) Policy-as-Code CI/CD gate for `/32` loopback and duplicate IP checks](./SETUP.md#13-policy-as-code-cicd-gate-with-open-policy-agent-conftest) – **Completed**
14. [Replaced static SSH Deploy Keys with ephemeral 1-hour GitHub App tokens from Vault](./SETUP.md#14-ephemeral-github-app-tokens-with-hashicorp-vault) – **Completed**
15. [Migrated Vault to a 3-node High-Availability Raft cluster on K3s with auto-unseal](./SETUP.md#15-migrate-single-node-vault-file-to-a-3-node-raft-cluster-on-k3s) – **Completed**
16. [Monitored HashiCorp Vault with Prometheus and Grafana (Dashboard `25314`)](./SETUP.md#16-monitor-hashicorp-vault-with-prometheus-and-grafana) – **Completed**
17. [Configured centralized LLDAP sign-in across Vault, AWX, TARANAC, and Grafana](./SETUP.md#17-centralized-ldap-sign-in-for-admin-uis-vault-awx-taranac--grafana) – **Completed**
18. [Monitored Ansible AWX with Prometheus and Grafana (Dashboard `12609`)](./SETUP.md#18-monitor-ansible-awx-with-prometheus-and-grafana) – **Completed**
19. [Monitored Cisco and Juniper routers over SNMPv3 with Prometheus and Grafana](./SETUP.md#19-monitor-cisco-and-juniper-routers-via-snmpv3-prometheus--grafana) – **Completed**
20. [Built automated break-glass failover templates and outage resilience workflows](./SETUP.md#20-fallback-templates-and-outage-resilience-workflows) – **Completed**
    * **Automated Health Probes & Dual-Lane Routing:** Updated `.github/workflows/trigger-awx.yml` to probe Vault, TARANAC, and LLDAP and automatically route between the Normal lane (`master_job_template`) and Break-Glass lane (`breakglass_job_template`).
    * **Test Case 1 — Full Outage (Vault, TARANAC & LLDAP Down):** **Passed** on first try using local break-glass credentials on both Cisco IOS (port `2222`) and Juniper Junos.
    * **Test Case 2 — Vault Down (TARANAC Up, LLDAP Up):** **Passed** after fix. Cisco IOS initially rejected local credentials because TARANAC was still online; resolved by adding a dedicated local-only `line vty 4` (`rotary 1`, port `2222`, `BREAKGLASS-AWX-ONLY` ACL for `192.168.50.243`) and setting `cisco_breakglass_ssh_port: 2222` in AWX.
    * **Test Case 3 — LLDAP Down (Vault Up, TARANAC Up):** **Passed** after fix. Juniper `JR1` initially rejected local `admin` passwords while TARANAC was online; resolved by setting `authentication-order [ tacplus password ]` on `JR1`.
    * **Test Case 4 — TARANAC Down (Vault Up, LLDAP Up):** **Passed** on first try using local break-glass credentials across all routers.
21. [Centralized Cisco and Juniper syslog with Vector and Grafana Loki (24-hour retention)](./SETUP.md#21-centralized-network-syslog-with-vector-and-grafana-loki) – **Completed**
# Multi-Vendor Network Automation CI/CD Pipeline (AWX, GitOps, OPA, TACACS+ & Vault)

This project automates network configuration updates for Cisco IOS and Juniper Junos devices. It uses a Git repository as the single source of truth—whenever changes are pushed, a local GitHub Actions runner validates inventory variables against Open Policy Agent (OPA) rules via Conftest, detects modified playbooks or feature variable files over the LAN, extracts the corresponding Ansible tags, and triggers a single master Ansible AWX Job Template (`site.yml`) using a least-privilege local bot token so only the changed features run. This approach stops manual configuration drift and invalid IP assignments before they reach live routers, scales cleanly without manual CI/CD or AWX template updates, and keeps deployments secure and visible with centralized LLDAP authentication across both routers (via TACACS+) and all four admin UIs (Vault, AWX, TARANAC, and Grafana), automated credential rotation and ephemeral GitHub token minting via a HashiCorp Vault Raft cluster, live Prometheus + Grafana monitoring across HashiCorp Vault, Ansible AWX, and Cisco/Juniper routers over SNMPv3, and custom Execution Environments.

> **Note:** This project is built from scratch for learning purposes to explore how each tool and workflow step fits together, and is not intended for direct production use. Hopefully, it gives you a clear starting point for your own lab!

## Prerequisites

| Category | Component | Requirement / Details |
| :--- | :--- | :--- |
| **Control Node & AWX** | Linux VM & Kubernetes | **Ubuntu Server** VM running **K3s** with **Ansible AWX**, **LLDAP**, **HashiCorp Vault Raft cluster**, and **Prometheus + Grafana** deployed as containers, plus a local **GitHub Self-Hosted Runner** for LAN triggering |
| **Version Control & CI/CD** | GitHub Private Repo | **HTTPS synchronization using ephemeral 1-hour GitHub App installation tokens** minted on demand by HashiCorp Vault (replacing static SSH Deploy Keys), with CI/CD triggering AWX via a least-privilege local `github-actions-bot` token |
| **Policy-as-Code** | Open Policy Agent (Conftest) | **Conftest** installed on the self-hosted runner to evaluate Rego policies (`policies/loopback.rego`) against `inventory/` before triggering AWX |
| **Network Lab & Devices** | EVE-NG & Target Routers | **EVE-NG** hosting virtual **Cisco IOS** (management via **SSH**) and **Juniper Junos** (management via **NETCONF**) routers with L3 reachability to AWX |
| **Authentication (AAA & Admin UIs)** | TARANAC & LLDAP | **TARANAC** (formerly known as **tacacsgui**) integrated with **LLDAP** over LDAP for centralized directory-backed TACACS+ router AAA, plus centralized LLDAP sign-in across **Vault**, **AWX**, **TARANAC**, and **Grafana** admin UIs |
| **Secrets Management** | HashiCorp Vault | **HashiCorp Vault Raft `StatefulSet`** on K3s using integrated Raft storage, the LDAP Secrets Engine (automated password rotation in LLDAP), the GitHub Secrets Plugin (dynamic 1-hour installation tokens), and LDAP Auth Method (`auth/ldap/`) for human admin login |
| **Monitoring & Observability** | Prometheus, SNMP Exporter & Grafana | **`kube-prometheus-stack`** and **`prometheus-snmp-exporter` (v0.31.0)** deployed on K3s via Helm with disk-safe Prometheus storage and persistent Grafana PVC (`1Gi`), scraping **Vault** (Dashboard **`25314`**) and **AWX** (`/api/v2/metrics/`, Dashboard **`12609`**) via `ServiceMonitor` and polling **Cisco/Juniper routers over SNMPv3 (`authPriv` SHA/AES-128)** via K8s Secrets (**NodePort `30300`**, custom **Network Devices (SNMPv3)** dashboard) |

## Architecture Topology
![Multi-Vendor Network Automation Topology](./assests/architecture.png)

## Project Notes
[![View Notes on Excalidraw](https://img.shields.io/badge/Project_Notes-Excalidraw-6965DB?style=for-the-badge&logo=excalidraw&logoColor=white)](https://app.excalidraw.com/s/1GkvF5YK7dJ/8NU2mcP2T52)

## Project Milestones & Progress

1. [Installed AWX (open-source Ansible Tower) on K3s](./SETUP.md#1-install-ansible-awx-on-k3s) – **Completed**
2. [Set up SSH key-based authentication between AWX and the private GitHub repository with project auto-sync on job launch](./SETUP.md#2-github-ssh-authentication--awx-project-auto-sync) – **Completed**
3. [Ran a playbook manually in Ansible AWX using target device local username and password authentication](./SETUP.md#3-run-playbook-manually-using-target-device-local-credentials) – **Completed**
4. [Verified direct SSH login authentication against the TARANAC (TACACS+) server without AWX](./SETUP.md#4-configure-taranac-tacacs-and-verify-direct-ssh-authentication) – **Completed**
5. [Verified AWX Job Template authentication against the target Cisco router via the TACACS+ server](./SETUP.md#5-verify-awx-job-template-authentication-via-tacacs) – **Completed**
6. [Configured GitHub Webhooks with an ngrok HTTPS tunnel to automatically trigger AWX Job Templates on code push](./SETUP.md#6-configure-github-webhooks-with-ngrok-https-tunnel) – **Completed**
7. [Deployed a local GitHub self-hosted runner on the AWX VM and configured GitHub Actions (CI/CD) to selectively trigger AWX Job Templates over LAN using a least-privilege local `github-actions-bot` token](./SETUP.md#7-deploy-github-self-hosted-runner-and-configure-selective-github-actions-cicd) – **Completed**
8. [Migrated inventories and device configurations to a modular Git-backed Source of Truth (`hosts.ini`, `group_vars`, and per-feature `host_vars` YAML files) with variable-driven playbooks and feature-level GitHub Actions triggers](./SETUP.md#8-migrate-to-modular-git-backed-source-of-truth) – **Completed**
9. [Tested Juniper devices using the juniper.device collection and resolved legacy Cisco IOS SSH algorithm issues by baking a custom Execution Environment](./SETUP.md#9-multi-vendor-support-juniper-junos-and-custom-execution-environment) – **Completed**
10. [Refactored playbooks into `playbooks/` with a root `site.yml` master dispatcher and dynamic tag-based GitHub Actions triggering for a single master AWX Job Template](./SETUP.md#10-refactor-to-master-siteyml-and-dynamic-tag-based-cicd) – **Completed**
11. [Deployed LLDAP on K3s and integrated it with TARANAC for centralized directory-backed AAA authentication](./SETUP.md#11-integrate-lldap-with-taranac-for-directory-backed-aaa) – **Completed**
12. [Implemented automated 24-hour LLDAP credential rotation and AWX runtime secret lookup with HashiCorp Vault](./SETUP.md#12-automated-credential-rotation-and-runtime-lookup-with-hashicorp-vault) – **Completed**
13. [Implemented an Open Policy Agent (OPA) Policy-as-Code CI/CD gate with Conftest to enforce `/32` Router-ID loopbacks (`Lo0`/`Loopback0`) and block duplicate or conflicting IPs across inventory before triggering AWX](./SETUP.md#13-policy-as-code-cicd-gate-with-open-policy-agent-conftest) – **Completed**
14. [Replaced static GitHub SSH Deploy Keys with ephemeral 1-hour GitHub App installation tokens minted on demand by HashiCorp Vault over HTTPS](./SETUP.md#14-ephemeral-github-app-tokens-with-hashicorp-vault) – **Completed**
15. [Migrated single-node HashiCorp Vault (`file` storage) to a 3-node High-Availability Raft `StatefulSet` cluster on K3s with zero data loss and cluster-aware auto-unseal](./SETUP.md#15-migrate-single-node-vault-file-to-a-3-node-raft-cluster-on-k3s) – **Completed**
16. [Deployed Prometheus and Grafana (`kube-prometheus-stack`) on K3s with persistent Grafana storage to monitor Vault cluster health, seal status, and API responses using Grafana Dashboard ID `25314`](./SETUP.md#16-monitor-hashicorp-vault-with-prometheus-and-grafana) – **Completed**
17. [Configured centralized LLDAP sign-in across Vault, AWX (`NetworkAutomation` org), TARANAC, and Grafana admin UIs using isolated read-only bind accounts and dedicated admin groups](./SETUP.md#17-centralized-ldap-sign-in-for-admin-uis-vault-awx-taranac--grafana) – **Completed**
18. [Configured Prometheus and Grafana monitoring for Ansible AWX (`/api/v2/metrics/`) using a local `System Auditor` Read token in a K8s `Secret`, `awx-metrics` `ServiceMonitor`, and Grafana Dashboard ID `12609`](./SETUP.md#18-monitor-ansible-awx-with-prometheus-and-grafana) – **Completed**
19. [Deployed `prometheus-snmp-exporter` (v0.31.0) on K3s over SNMPv3 (`authPriv` SHA/AES-128) with a custom `routing_mib` `ConfigMap` and **Network Devices (SNMPv3)** Grafana dashboard to monitor Cisco IOS and Juniper Junos interfaces, BGP/OSPF peers, and uptime](./SETUP.md#19-monitor-cisco-and-juniper-routers-via-snmpv3-prometheus--grafana) – **Completed**
20. [Build break-glass fallback templates and resilience workflows for Vault, TACACS+, and LLDAP outages](./SETUP.md#20-fallback-templates-and-outage-resilience-workflows) – **In Progress**
    * **Scenario 1 — Full Outage (Vault, TARANAC & LLDAP Unreachable):** Fallback AWX Job Template using target device local break-glass credentials (`admin` via router `local` / `password` fallback)
    * **Scenario 2 — Vault-Only Unreachable:** Fallback AWX template/credential path when `Vault-LDAP-Lookup` fails while TARANAC and LLDAP remain reachable
    * **Scenario 3 — LLDAP-Only Unreachable:** Fallback authentication path using a TARANAC-local emergency account or device local credentials when directory-backed authentication fails
---
trigger: always_on
---

# Network Automation MCP Workflow (Read-Only Discovery + Dynamic Ansible MCP Selection)

1. **Live Discovery (Read-Only):**
   - For **Cisco IOS / IOS-XE** targets (`CR1`, `CR2`), inspect live device state first using the `ios-xe` MCP server (`show_command`).
   - For **Juniper Junos** targets (`JR1`), inspect live device state first using the `junos` MCP server with read-only tools only: `get_router_list`, `gather_device_facts`, `execute_junos_command`, `execute_junos_command_batch`, `get_junos_config`, and `junos_config_diff`.
   - **Strict Read-Only Guardrail (`junos`):** Never invoke `load_and_commit_config`, `confirm_commit`, `render_and_apply_j2_template`, or `execute_junos_pfe_command`. Never call `ios-xe` against Juniper hosts or `junos` against Cisco hosts. All configuration changes must be written as Ansible playbooks/vars, validated with `ansible_lint`, and deployed via Git -> OPA -> AWX.
   - For any other platform without an active read-only MCP server, inspect the repository inventory, `host_vars`/`group_vars`, and existing playbooks first.
   - Never assume interface, routing, NTP, or AAA state without checking live output or existing repo definitions first.

2. **Propose Before Generating:**
   - Compare current state against the requested desired state.
   - Present a concise diff summary (current vs. desired changes) before modifying or creating files.

3. **Dynamic Module Selection via Ansible MCP:**
   - Never suggest manual CLI configuration pushes. Translate all configuration changes into idempotent Ansible playbooks/vars following the existing repository structure.
   - Before writing tasks, query the `ansible` MCP server (`ade_environment_info`, `ansible_content_best_practices`, and any discovery tools exposed by `list_available_tools`) to confirm which vendor collections are installed in the container.
   - Let the installed collections and Ansible best practices drive module selection for the target device:
     - Always use Fully Qualified Collection Names (FQCN) from collections confirmed installed in the environment.
     - Prefer idempotent resource modules over raw CLI config modules whenever the installed collection provides one.
     - If the target device requires a collection that is not installed in the container, stop and report the missing collection before generating tasks.
   - Match the target host's existing inventory group and connection variables; never hardcode credentials, enable secrets, or tokens.
   - **Repository Layout & CI/CD Tag Contract (Required for `trigger-awx.yml`):**
     - Always use `.yml` file extensions.
     - Existing inventory groups: `cisco_ios`, `juniper_junos`. Existing hosts: `CR1`, `CR2`, `JR1`.
     - Feature playbooks go in `playbooks/<feature>.yml` and must be imported in `site.yml` with `tags: [<feature>]` matching the exact filename stem.
     - Fleet-wide feature variables go in `inventory/group_vars/all/<feature>.yml`.
     - Per-device feature variables go in `inventory/host_vars/<hostname>/<feature>.yml` (never flat `host_vars/<hostname>.yml`).
     - Keep vendor connection/OS settings in flat `inventory/group_vars/cisco_ios.yml` and `inventory/group_vars/juniper_junos.yml`. If adding vendor-scoped feature vars later, convert the flat file into `inventory/group_vars/<vendor>/connection.yml` before adding `inventory/group_vars/<vendor>/<feature>.yml`.

4. **Mandatory Validation Loop via Ansible MCP:**
   - Run `ansible_lint` via the `ansible` MCP server on every new or modified playbook in `/workspace`.
   - If `ansible_lint` flags an unresolved, deprecated, or non-idempotent module or invalid parameters, revise the module choice against the installed collection and re-run `ansible_lint` until it passes with zero errors.
   - Remember that the `ansible` MCP server reads `/home/lawi/awx` (mounted as `/workspace`). If edits were made on Windows, remind the user to sync via Git before linting.

5. **Safe Handoff:**
   - Stop after lint passes and summarize the files created/modified, the collections/modules selected, and the lint result so the user can review `git diff`, commit, and push to the GitHub/AWX pipeline.
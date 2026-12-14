# Network Automation MCP Setup Guide (`ios-xe` + `junos` + `ansible`)

This guide provides a **copy-and-paste, step-by-step setup** for a **Multi-Vendor Read-Only Discovery to Idempotent Ansible** workflow using **Antigravity IDE (Windows)**, **on-demand Docker `--stdio` containers over SSH on the AWX VM (`192.168.50.243`)**, and **GitHub Actions + AWX**.

All three MCP servers (`ios-xe`, `junos`, and `ansible`) are spawned automatically by Antigravity on demand (`docker run --rm -i ...`) and removed automatically when the session closes—no always-running MCP containers, exposed HTTP ports, or Bearer tokens are required.

---

## Architecture Overview

| Component | Host / Path | Transport & Auth | Role |
| --- | --- | --- | --- |
| **Antigravity IDE** | Windows (`%USERPROFILE%\.gemini\config\mcp_config.json`) | SSH (`BatchMode=yes`) + Docker `--stdio` | Spawns MCP containers on demand and orchestrates discovery, playbooks, and linting |
| **`ios-xe-mcp-server`** | AWX VM (`/home/lawi/mcp-docker/network-mcp-docker-suite`) | Docker `--stdio` (`--env-file .env`) | Live read-only Cisco IOS-XE discovery (`show_command` only) |
| **`junos-mcp-server`** | AWX VM (`/home/lawi/mcp-docker/junos-mcp-server`) | Docker `--stdio` (`--user 1000:1000`) | Live read-only Juniper Junos discovery (`JR1`, 6 read-only tools allowed) |
| **`ansible-devtools-mcp:local`** | AWX VM (`/home/lawi/mcp-docker/ansible-devtools-custom`) | Docker `--stdio` (`--user 1000:1000`) | Environment inspection, best practices, and `ansible_lint` against `/workspace` |
| **Network-as-Code Repo** | AWX VM (`/home/lawi/awx` mounted to `/workspace`) | Git + GitHub Actions (`trigger-awx.yml`) | Runs OPA Conftest checks, probes control plane, and launches scoped AWX jobs |

### Core Guardrails

* **Cisco Read-Only Live Discovery:** `ios-xe-mcp-server` runs with `IOS_XE_READ_ONLY=true`, unregistering `config_command` so only `show_command` is available.
* **Juniper Three-Layer Read-Only Discovery:** `junos-mcp-server` enforces read-only access across three layers:
  1. **Device RBAC (`JR1`):** Custom `mcp-readonly` class granting `view` and `view-configuration` (secrets masked, zero write permissions) plus explicit `deny-commands`.
  2. **Container Guardrails:** Mounted read-only `block.cfg` (`.*`) rejecting every candidate configuration line and `block.cmd` blocking disruptive operational commands before PyEZ contacts `JR1`.
  3. **Client Controls:** Disable `load_and_commit_config`, `confirm_commit`, `render_and_apply_j2_template`, and `execute_junos_pfe_command` in Antigravity if per-tool toggles are available.
* **Idempotent Code Generation & Linting:** All configuration changes for Cisco and Juniper are written as Ansible playbooks/variables, validated with `ansible_lint` in `/workspace`, and deployed via Git → OPA → AWX.

---

## Prerequisites

* **AWX VM (`192.168.50.243`):** Linux host with Docker, Docker Compose v2, Git, Python 3, `jq`, and user `lawi` (UID `1000`, GID `1000`).
* **Windows Workstation:** PowerShell, OpenSSH client, and Antigravity IDE installed.
* **Network-as-Code Repository:** Cloned at `/home/lawi/awx` on the AWX VM (keep it outside `~/.ssh` so Docker volume mounts never touch SSH keys).

Run on the **AWX VM (`lawi@192.168.50.243`)** to verify the repository and UID/GID:

```bash
git -C /home/lawi/awx status
echo "$(id -u):$(id -g)"
```

*Expected UID/GID output:* `1000:1000`

---

## Part 1: Build `ios-xe-mcp-server` (`stdio` + Read-Only Mode)

Run all commands in Part 1 on the **AWX VM (`lawi@192.168.50.243`)**.

### 1.1 Prepare the `network-mcp-docker-suite` Directory

Skip `git clone` if `/home/lawi/mcp-docker/network-mcp-docker-suite` already exists:

```bash
mkdir -p /home/lawi/mcp-docker
cd /home/lawi/mcp-docker
git clone <YOUR_NETWORK_MCP_DOCKER_SUITE_REPO_URL> network-mcp-docker-suite
cd /home/lawi/mcp-docker/network-mcp-docker-suite
```

### 1.2 Create `.env` Using `cat <<'EOF'` (Credentials & Read-Only Guardrail)

Replace `<YOUR_IOS_XE_USERNAME>`, `<YOUR_IOS_XE_PASSWORD>`, and `<YOUR_ENABLE_SECRET>` with your lab credentials (leave `IOS_XE_ENABLE_SECRET=` empty if your user logs straight into privilege 15; **never** commit `.env` to Git):

```bash
cd /home/lawi/mcp-docker/network-mcp-docker-suite

cat <<'EOF' > .env
# --- MCP Transport ---
MCP_TRANSPORT=stdio

# --- Strict Read-Only Guardrail ---
IOS_XE_READ_ONLY=true

# --- Cisco IOS-XE Device Credentials (Read-Only / Show User Recommended) ---
IOS_XE_USERNAME=<YOUR_IOS_XE_USERNAME>
IOS_XE_PASSWORD=<YOUR_IOS_XE_PASSWORD>
IOS_XE_ENABLE_SECRET=
IOS_XE_PORT=22
EOF

chmod 600 .env
grep -E '^(MCP_TRANSPORT|IOS_XE_READ_ONLY)=' .env
```

*Expected output:*

```text
MCP_TRANSPORT=stdio
IOS_XE_READ_ONLY=true
```

### 1.3 Patch `ios_xe_mcp_server.py` for `stdio` Mode Using `cat <<'EOF'`

By default, `ios_xe_mcp_server.py` hardcodes `streamable-http`. Run this script to add `MCP_TRANSPORT=stdio` / `--stdio` support (`show_banner=False` keeps `stdout` pure JSON-RPC) while preserving HTTP mode as the fallback:

```bash
cat <<'EOF' > /tmp/patch_iosxe.py
from pathlib import Path

p = Path("/home/lawi/mcp-docker/network-mcp-docker-suite/ios-xe-mcp-server/ios_xe_mcp_server.py")
text = p.read_text()

if 'mcp.run(transport="stdio", show_banner=False)' in text:
    print("Already patched for stdio.")
else:
    old = '''# Start Server (HTTP Mode for MCP client integration)
if __name__ == "__main__":
    import os
    
    # Get configuration from environment
    mcp_host = os.getenv("MCP_HOST", "127.0.0.1")
    mcp_port = int(os.getenv("MCP_PORT", "8003"))
    mcp_host = apply_mcp_http_security(mcp, mcp_host)
    
    mode_str = "READ-ONLY (show commands only)" if READ_ONLY_MODE else "READ-WRITE (config enabled)"
    enable_str = "Enable secret: configured" if ENABLE_SECRET else "Enable secret: not set (using priv 15 login)"
    logger.info(f"Starting SECURE IOS XE MCP server on {mcp_host}:{mcp_port}")
    logger.info(f"Mode: {mode_str}")
    logger.info(f"{enable_str}")
    logger.info("Security: Environment-only credentials, no password parameters accepted")
    mcp.run(transport="streamable-http", host=mcp_host, port=mcp_port)'''

    new = '''# Start Server (supports stdio or streamable-http transport)
if __name__ == "__main__":
    import os
    import sys

    mcp_transport = os.getenv("MCP_TRANSPORT", "streamable-http").strip().lower()
    if "--stdio" in sys.argv:
        mcp_transport = "stdio"

    mode_str = "READ-ONLY (show commands only)" if READ_ONLY_MODE else "READ-WRITE (config enabled)"
    enable_str = "Enable secret: configured" if ENABLE_SECRET else "Enable secret: not set (using priv 15 login)"

    if mcp_transport == "stdio":
        logger.info("Starting SECURE IOS XE MCP server on stdio transport")
        logger.info(f"Mode: {mode_str}")
        logger.info(f"{enable_str}")
        logger.info("Security: Environment-only credentials, no password parameters accepted")
        mcp.run(transport="stdio", show_banner=False)
    else:
        mcp_host = os.getenv("MCP_HOST", "127.0.0.1")
        mcp_port = int(os.getenv("MCP_PORT", "8003"))
        mcp_host = apply_mcp_http_security(mcp, mcp_host)

        logger.info(f"Starting SECURE IOS XE MCP server on {mcp_host}:{mcp_port}")
        logger.info(f"Mode: {mode_str}")
        logger.info(f"{enable_str}")
        logger.info("Security: Environment-only credentials, no password parameters accepted")
        mcp.run(transport="streamable-http", host=mcp_host, port=mcp_port)'''

    assert old in text, "Target startup block not found in ios_xe_mcp_server.py"
    p.write_text(text.replace(old, new, 1))
    print("Patched ios_xe_mcp_server.py OK.")
EOF

python3 /tmp/patch_iosxe.py
rm -f /tmp/patch_iosxe.py
```

### 1.4 Build the Image (and Stop Any Persistent Container)

```bash
cd /home/lawi/mcp-docker/network-mcp-docker-suite
docker compose build ios-xe-mcp-server
docker compose down 2>/dev/null || true
```

### 1.5 Smoke-Test `ios-xe` Over `stdio`

Run `/app/.venv/bin/python ios_xe_mcp_server.py --stdio` directly (avoiding `uv run` startup overhead) and verify `stdout` returns a single JSON-RPC `initialize` line:

```bash
printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"local-test","version":"0.1"}}}\n' \
  | docker run --rm -i \
      --env-file /home/lawi/mcp-docker/network-mcp-docker-suite/.env \
      -e MCP_TRANSPORT=stdio \
      network-mcp-docker-suite-ios-xe-mcp-server:latest \
      /app/.venv/bin/python ios_xe_mcp_server.py --stdio 2>/dev/null
```

*Verification:* Output is a single valid JSON-RPC line containing `"name":"ios-xe-mcp-server"`.

---

## Part 2: Configure & Build `junos-mcp-server` (`stdio` + Read-Only Mode)

`junos-mcp-server` natively supports `-t stdio` (`jmcp.py`), so no code edits or Bearer tokens are needed. You lock down `JR1` via Junos RBAC, bake in `block.cfg` / `block.cmd`, and let Antigravity spawn the container over SSH on demand.

### 2.1 Configure Read-Only RBAC (`mcp-readonly`) and `mcp-ro` on Juniper Junos (`JR1`)

Do **not** assign Junos's built-in `read-only` class to `mcp-ro`: it omits `view-configuration`, which causes `get_junos_config` and `junos_config_diff` to fail. Creating a custom `mcp-readonly` class grants `view` and `view-configuration` while omitting `secret` (masking encrypted passwords/keys from LLM output) and denying configuration mode.

Log into `JR1` and run:

```junos
configure

# 1. Custom read-only class (operational + config view with secrets masked; writes/disruptive commands denied)
set system login class mcp-readonly permissions [ view view-configuration interface routing network access ]
set system login class mcp-readonly deny-commands "(configure|edit|request system|clear|restart|file delete|file copy|start shell)"

# 2. Dedicated read-only service account (password-based; you will be prompted for the password)
set system login user mcp-ro full-name "Junos MCP Read-Only Service Account"
set system login user mcp-ro class mcp-readonly
set system login user mcp-ro authentication plain-text-password

# 3. Ensure SSHv2 and NETCONF over SSH are enabled (required by PyEZ)
set system services ssh protocol-version v2
set system services netconf ssh

commit check
commit comment "Add read-only mcp-readonly class and mcp-ro user for Junos MCP"
exit
```

*AAA & Syslog Notes for `JR1`:*

* **TARANAC / LLDAP (`authentication-order [ tacplus password ]`):** When TARANAC is reachable, Junos authenticates against TACACS+ first and only falls back to the local password if TARANAC is unreachable. Create `mcp-ro` in LLDAP/TARANAC with `service = junos-exec` mapped to `local-user-name = mcp-ro`; the local `plain-text-password` configured above then provides automatic break-glass fallback during AAA outages.
* **Syslog inspection (optional):** If you want Antigravity to run `show log messages`, add `set system syslog file messages archive world-readable` on `JR1`.

### 2.2 Verify Password-Based RBAC and NETCONF from the AWX VM

Run on the **AWX VM (`lawi@192.168.50.243`)** (replace `<JR1_MGMT_IP>` with `JR1`'s IP from `inventory/hosts.ini`):

```bash
JR1_IP="<JR1_MGMT_IP>"

# 1. Confirm authorization class and permissions
ssh -o PubkeyAuthentication=no "mcp-ro@${JR1_IP}" "show cli authorization"

# 2. Confirm operational + config read works (with secrets masked)
ssh -o PubkeyAuthentication=no "mcp-ro@${JR1_IP}" "show configuration interfaces lo0 | display set"

# 3. Confirm write access is rejected by Junos
ssh -o PubkeyAuthentication=no "mcp-ro@${JR1_IP}" "configure"

# 4. Confirm NETCONF subsystem responds (use -p 22 if connecting over port 22 instead of 830)
ssh -o PubkeyAuthentication=no -p 830 -s "mcp-ro@${JR1_IP}" netconf <<< '<rpc><close-session/></rpc>]]>]]>'
```

*Verification:* `show cli authorization` lists `mcp-readonly` with `view` and `view-configuration` (no `configure` or `secret`), `show configuration` returns `lo0`, `configure` is denied, and NETCONF returns `<hello xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">`.

### 2.3 Clone `junos-mcp-server` and Create Guardrail Files

Run on the **AWX VM (`lawi@192.168.50.243`)**:

```bash
mkdir -p /home/lawi/mcp-docker
cd /home/lawi/mcp-docker
git clone https://github.com/Juniper/junos-mcp-server.git
cd /home/lawi/mcp-docker/junos-mcp-server

cat <<'EOF' > block.cfg
# Enforce read-only MCP: reject every candidate configuration line
.*
EOF

cat <<'EOF' > block.cmd
# Reject disruptive or config-entering operational commands
^configure
^edit
^request system
^clear
^restart
^file delete
^file copy
^start shell
EOF
```

### 2.4 Build the Docker Image (and Stop Any Persistent Container)

```bash
cd /home/lawi/mcp-docker/junos-mcp-server
docker build -t junos-mcp-server:latest .
docker compose down 2>/dev/null || true

docker images junos-mcp-server:latest
docker run --rm junos-mcp-server:latest cat /app/block.cfg /app/block.cmd
```

### 2.5 Create `config/devices.json` Using `cat <<'EOF'`

Replace `<JR1_MGMT_IP>` and `<MCP_RO_PASSWORD>` (keep `port` as an integer—`22` or `830`—matching your NETCONF test):

```bash
cd /home/lawi/mcp-docker/junos-mcp-server
mkdir -p config

cat <<'EOF' > config/devices.json
{
  "JR1": {
    "ip": "<JR1_MGMT_IP>",
    "port": 22,
    "username": "mcp-ro",
    "auth": {
      "type": "password",
      "password": "<MCP_RO_PASSWORD>"
    }
  }
}
EOF

chmod 600 config/devices.json
jq empty config/devices.json && ls -l config/devices.json
```

*Verification:* `jq` exits silently with status `0` and `config/devices.json` has `-rw-------` permissions.

### 2.6 Smoke-Test `junos` Over `stdio`

Run `junos-mcp-server:latest` as `--user 1000:1000` with `HOME=/tmp` (so it can read your `0600` `devices.json` owned by `lawi` and PyEZ/Paramiko have a writable home):

```bash
printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"local-test","version":"0.1"}}}\n' \
  | docker run --rm -i \
      --user 1000:1000 \
      -e HOME=/tmp \
      -v /home/lawi/mcp-docker/junos-mcp-server/config:/app/config:ro \
      -v /home/lawi/mcp-docker/junos-mcp-server/block.cfg:/app/block.cfg:ro \
      -v /home/lawi/mcp-docker/junos-mcp-server/block.cmd:/app/block.cmd:ro \
      junos-mcp-server:latest \
      python jmcp.py -f /app/config/devices.json -t stdio 2>/dev/null
```

*Verification:* Output is a single valid JSON-RPC line containing `"name":"jmcp-server"`.

---

## Part 3: Build & Verify Custom `ansible-devtools-mcp:local` Image

The upstream `ghcr.io/ansible/devtools-mcp-server:latest` image (UBI 10) does not ship with Python `ansible-dev-tools`, SSH/NETCONF libraries, or Cisco and Juniper collections pre-installed. Building a custom local image installs the full Python virtual environment, pins your collection versions into `/usr/share/ansible/collections`, and routes Ansible/XDG runtime caches to `/tmp` so running as UID `1000:1000` works without permission errors.

Run all commands in Part 3 on the **AWX VM (`lawi@192.168.50.243`)**.

### 3.1 Create the Build Directory and `Dockerfile` Using `cat <<'EOF'`

```bash
mkdir -p /home/lawi/mcp-docker/ansible-devtools-custom
cd /home/lawi/mcp-docker/ansible-devtools-custom

cat <<'EOF' > Dockerfile
FROM ghcr.io/ansible/devtools-mcp-server:latest

USER 0

# Install Python 3, pip, build tools, git, and ssh via microdnf (UBI 10)
RUN microdnf install -y --nodocs --setopt=install_weak_deps=0 \
        python3 \
        python3-pip \
        python3-devel \
        gcc \
        git-core \
        openssh-clients \
    && microdnf clean all

# Install ansible-dev-tools plus SSH/NETCONF libraries for IOS-XE and Junos playbooks
RUN python3 -m venv /opt/ansible-venv \
    && /opt/ansible-venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/ansible-venv/bin/pip install --no-cache-dir \
        ansible-dev-tools \
        ansible-pylibssh \
        paramiko \
        ncclient

ENV VIRTUAL_ENV="/opt/ansible-venv"
ENV PATH="/opt/ansible-venv/bin:${PATH}"
ENV ANSIBLE_COLLECTIONS_PATH="/usr/share/ansible/collections"

# Pre-install collections from your repo's collections/requirements.yml
RUN /opt/ansible-venv/bin/ansible-galaxy collection install \
        -p /usr/share/ansible/collections \
        cisco.ios:11.7.1 \
        juniper.device:2.0.8 \
        ansible.netcommon:8.8.0 \
    && chmod -R a+rX /opt/ansible-venv /usr/share/ansible/collections \
    && rm -rf /root/.ansible /tmp/.ansible /tmp/.cache /tmp/.config \
    && chmod 1777 /tmp

# Set runtime temp/cache paths after build steps so USER 1001 or 1000 creates them cleanly
ENV ANSIBLE_HOME="/tmp/.ansible"
ENV ANSIBLE_LOCAL_TEMP="/tmp/.ansible/tmp"
ENV XDG_CACHE_HOME="/tmp/.cache"
ENV XDG_CONFIG_HOME="/tmp/.config"

USER 1001
EOF
```

### 3.2 Build `ansible-devtools-mcp:local`

```bash
docker build -t ansible-devtools-mcp:local /home/lawi/mcp-docker/ansible-devtools-custom
```

### 3.3 Verify Versions, Collections, and `stdio` Inside the Image

Run these checks using the exact `--user 1000:1000` and `HOME=/tmp` flags that Antigravity passes at runtime:

```bash
docker run --rm --user 1000:1000 -e HOME=/tmp --entrypoint sh ansible-devtools-mcp:local \
  -c "python3 --version && ansible --version | head -n 2 && ansible-lint --version && ade --version && ansible-galaxy collection list"

printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"local-test","version":"0.1"}}}\n' \
  | docker run --rm -i --user 1000:1000 -e HOME=/tmp -v /home/lawi/awx:/workspace -e WORKSPACE_ROOT=/workspace ansible-devtools-mcp:local --stdio
```

*Verified stack reference:*

* **Python:** `3.12.16`
* **Ansible Core:** `2.21.7`
* **Ansible Lint:** `26.11.1`
* **ADE:** `26.11.0`
* **Collections:** `ansible.netcommon 8.8.0`, `ansible.utils 6.1.1` (installed automatically as a dependency), `cisco.ios 11.7.1`, `juniper.device 2.0.8`
* **`stdio` output:** Single JSON-RPC line containing `"name":"ansible-mcp-server"`

---

## Part 4: Configure Passwordless SSH (Windows → AWX VM)

Antigravity spawns all three MCP servers (`ios-xe`, `junos`, and `ansible`) over SSH using `--stdio`, which requires non-interactive (`BatchMode=yes`) key authentication.

Run all commands in Part 4 in **Windows PowerShell**.

### 4.1 Generate a Passphrase-Less Key & Authorize It on the AWX VM

Skip `ssh-keygen` if `$env:USERPROFILE\.ssh\awx_vm_ed25519` already exists:

```powershell
$keyPath = "$env:USERPROFILE\.ssh\awx_vm_ed25519"
if (-not (Test-Path $keyPath)) {
    ssh-keygen -t ed25519 -f $keyPath -N '""'
}

Get-Content "$keyPath.pub" | ssh lawi@192.168.50.243 "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

### 4.2 Verify Non-Interactive SSH

```powershell
ssh -i "$env:USERPROFILE\.ssh\awx_vm_ed25519" -o BatchMode=yes lawi@192.168.50.243 "docker --version"
```

*Verification:* Docker prints its version immediately with no password or passphrase prompt.

### 4.3 Smoke-Test All Three Windows → SSH → Docker MCP Pipes

Send an MCP `initialize` JSON-RPC request through SSH to each container:

```powershell
$key = "$env:USERPROFILE\.ssh\awx_vm_ed25519"
$init = '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"win-ssh-test","version":"0.1"}}}'

# 1. Test ios-xe
$init | ssh -i $key -o BatchMode=yes lawi@192.168.50.243 "docker run --rm -i --env-file /home/lawi/mcp-docker/network-mcp-docker-suite/.env -e MCP_TRANSPORT=stdio network-mcp-docker-suite-ios-xe-mcp-server:latest /app/.venv/bin/python ios_xe_mcp_server.py --stdio 2>/dev/null"

# 2. Test junos
$init | ssh -i $key -o BatchMode=yes lawi@192.168.50.243 "docker run --rm -i --user 1000:1000 -e HOME=/tmp -v /home/lawi/mcp-docker/junos-mcp-server/config:/app/config:ro -v /home/lawi/mcp-docker/junos-mcp-server/block.cfg:/app/block.cfg:ro -v /home/lawi/mcp-docker/junos-mcp-server/block.cmd:/app/block.cmd:ro junos-mcp-server:latest python jmcp.py -f /app/config/devices.json -t stdio 2>/dev/null"

# 3. Test ansible
$init | ssh -i $key -o BatchMode=yes lawi@192.168.50.243 "docker run --rm -i --user 1000:1000 -e HOME=/tmp -v /home/lawi/awx:/workspace -e WORKSPACE_ROOT=/workspace ansible-devtools-mcp:local --stdio"
```

*Verification:* Each command prints a single-line JSON-RPC `result` containing `"name":"ios-xe-mcp-server"`, `"name":"jmcp-server"`, and `"name":"ansible-mcp-server"`.

---

## Part 5: Register All Three MCP Servers in Antigravity

Run this PowerShell block to merge `ios-xe`, `junos`, and `ansible` into `%USERPROFILE%\.gemini\config\mcp_config.json` **without affecting any existing MCP servers** (such as `terraform`, `aws-mcp`, or `excalidraw`), and write it **without a UTF-8 BOM**:

```powershell
$configPath = "$env:USERPROFILE\.gemini\config\mcp_config.json"
$sshKeyForward = ($env:USERPROFILE -replace '\\', '/') + "/.ssh/awx_vm_ed25519"

New-Item -ItemType Directory -Path (Split-Path $configPath) -Force | Out-Null

if (Test-Path $configPath) {
    $cfg = Get-Content $configPath -Raw | ConvertFrom-Json
} else {
    $cfg = [pscustomobject]@{ mcpServers = [pscustomobject]@{} }
}
if (-not $cfg.mcpServers) {
    $cfg | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) -Force
}

$newServers = @'
{
  "ios-xe": {
    "command": "ssh",
    "args": [
      "-i",
      "__SSH_KEY__",
      "-o",
      "BatchMode=yes",
      "lawi@192.168.50.243",
      "docker run --rm -i --env-file /home/lawi/mcp-docker/network-mcp-docker-suite/.env -e MCP_TRANSPORT=stdio network-mcp-docker-suite-ios-xe-mcp-server:latest /app/.venv/bin/python ios_xe_mcp_server.py --stdio"
    ]
  },
  "junos": {
    "command": "ssh",
    "args": [
      "-i",
      "__SSH_KEY__",
      "-o",
      "BatchMode=yes",
      "lawi@192.168.50.243",
      "docker run --rm -i --user 1000:1000 -e HOME=/tmp -v /home/lawi/mcp-docker/junos-mcp-server/config:/app/config:ro -v /home/lawi/mcp-docker/junos-mcp-server/block.cfg:/app/block.cfg:ro -v /home/lawi/mcp-docker/junos-mcp-server/block.cmd:/app/block.cmd:ro junos-mcp-server:latest python jmcp.py -f /app/config/devices.json -t stdio"
    ]
  },
  "ansible": {
    "command": "ssh",
    "args": [
      "-i",
      "__SSH_KEY__",
      "-o",
      "BatchMode=yes",
      "lawi@192.168.50.243",
      "docker run --rm -i --user 1000:1000 -e HOME=/tmp -v /home/lawi/awx:/workspace -e WORKSPACE_ROOT=/workspace ansible-devtools-mcp:local --stdio"
    ]
  }
}
'@.Replace('__SSH_KEY__', $sshKeyForward) | ConvertFrom-Json

foreach ($prop in $newServers.PSObject.Properties) {
    $cfg.mcpServers | Add-Member -NotePropertyName $prop.Name -NotePropertyValue $prop.Value -Force
}

$jsonOut = $cfg | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText($configPath, $jsonOut, [System.Text.UTF8Encoding]::new($false))

Write-Host "Registered MCP servers:"
(Get-Content $configPath -Raw | ConvertFrom-Json).mcpServers.PSObject.Properties.Name
```

Reload or restart Antigravity, then open **Additional Options (`...`) > MCP Servers**:

* Confirm `ios-xe`, `junos`, and `ansible` are connected (alongside any existing servers).
* Expand `ios-xe` and confirm only `show_command` is listed (`config_command` must not appear).
* Expand `junos` (10 tools loaded). If per-tool toggles are available in the UI, keep only the 6 read-only tools enabled and disable the 4 write/low-level tools:

| Policy | Junos MCP Tools | Purpose |
| --- | --- | --- |
| **Keep enabled (6)** | `get_router_list`, `gather_device_facts`, `execute_junos_command`, `execute_junos_command_batch`, `get_junos_config`, `junos_config_diff` | Live read-only discovery and drift inspection |
| **Disable / block (4)** | `load_and_commit_config`, `confirm_commit`, `render_and_apply_j2_template`, `execute_junos_pfe_command` | Direct config pushes, Jinja2 commits, and low-level PFE execution |

---

## Part 6: End-to-End Verification & Pilot Tests

### 6.1 Cisco IOS-XE Pilot (`S1` / `192.168.50.190`)

Open a **New Conversation** in Antigravity and run:

> "Check the NTP and Loopback interface configuration on `192.168.50.190` using the `ios-xe` MCP server. Query the `ansible` MCP server (`ade_environment_info`) to confirm installed collections, compare live state against `inventory/host_vars/SW1/` and `inventory/group_vars/all/ntp.yml`, propose any drift fixes, and validate with `ansible_lint` on `/workspace/site.yml`."

### 6.2 Juniper Junos Pilot (`JR1`)

Open a **New Conversation** in Antigravity and run:

> "Using the `junos` MCP server, call `get_router_list`, `gather_device_facts`, and inspect the loopback interfaces on `JR1`. Compare the live state against `inventory/host_vars/JR1/loopback_interfaces.yml`, report any drift, and query the `ansible` MCP server to confirm which `juniper.device` module handles updates."

### Expected Results

1. `ios-xe` spawns on demand, executes `show_command` against `192.168.50.190`, and returns live state.
2. `junos` spawns on demand, executes only read-only tools against `JR1` (`get_router_list`, `gather_device_facts`, `get_junos_config` / `execute_junos_command`), and never invokes blocked write tools.
3. `ansible` spawns on demand, runs `ade_environment_info`, and confirms Python `3.12.16`, Ansible Core `2.21.7`, Ansible Lint `26.11.1`, and your pinned `cisco.ios` / `juniper.device` collections.
4. On the AWX VM, `docker ps` shows all three containers running only while Antigravity is open, and `--rm` removes them automatically when Antigravity exits or reloads.

---

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `PermissionError: [Errno 13]` during `ansible_lint` (`fix: true`) | Container ran as default `USER 1001` while `/home/lawi/awx` is owned by UID `1000` (`lawi`) | Keep `--user 1000:1000 -e HOME=/tmp` inside the `docker run` command string in `mcp_config.json` |
| `Error: [Errno 13] Permission denied: '/app/config/devices.json'` in `junos` | Container's default non-root UID cannot read `0600` files owned by UID `1000` (`lawi`) | Keep `--user 1000:1000 -e HOME=/tmp` in the `junos` `docker run` command string |
| Antigravity fails to parse `ios-xe` or `junos` stdio response | Non-JSON text (like FastMCP banner or `uv run` output) written to `stdout` | Invoke `/app/.venv/bin/python ios_xe_mcp_server.py --stdio` with `show_banner=False`, and keep logs on `stderr` |
| SSH hangs or prompts during MCP startup | Key has a passphrase or is not authorized in `~/.ssh/authorized_keys` on `192.168.50.243` | Use a passphrase-less key (`awx_vm_ed25519`) with `-o BatchMode=yes` and re-test Part 4.2 |
| `get_junos_config` fails with authorization error on `JR1` | User assigned Junos built-in `read-only` class (lacks `view-configuration`) | Assign the custom `mcp-readonly` class from Part 2.1 containing `view` and `view-configuration` |
| `JR1` rejects `mcp-ro` local password while TARANAC is online | Under `authentication-order [ tacplus password ]`, Junos stops on TACACS+ rejection instead of falling back locally | Add `mcp-ro` to LLDAP/TARANAC mapping `service = junos-exec` to `local-user-name = mcp-ro` |
| `show log messages` returns `could not open 'messages'` on `JR1` | Junos restricts syslog reads without `maintenance` permission | Add `set system syslog file messages archive world-readable` on `JR1` |
| `ansible_lint` still reports old errors after editing in Antigravity | Local Windows repo (`C:\Users\Lawi\Desktop\awx`) and AWX VM repo (`/home/lawi/awx`) are out of sync | Commit & push from Windows, then run `git -C /home/lawi/awx pull` |
| Collections missing in `ansible` MCP when running with `-e HOME=/tmp` | Image was built without `ENV ANSIBLE_COLLECTIONS_PATH="/usr/share/ansible/collections"` or `chmod -R a+rX` | Rebuild using the `Dockerfile` in Part 3.1 |

# Troubleshooting & Lessons Learned

> [← Back to Project Overview](./README.md) | [Setup Guide](./SETUP.md)

A log of real errors encountered while building this multi-vendor AWX + GitOps + TACACS+ pipeline from scratch, why each issue occurred, and how it was resolved.

## Quick Index

| \# | Component | Error / Symptom | Root Cause | 
| ----- | ----- | ----- | ----- | 
| 1 | Cisco IOS / AWX EE | `Incompatible ssh peer (no acceptable kex algorithm)` | Default AWX EE lacks `ansible-pylibssh` and falls back to `paramiko`, which rejects legacy Cisco IOS SSH KEX algorithms | 
| 2 | K3s / AWX Custom EE | `Error creating pod: timed out waiting for the condition, ErrImageNeverPull` | K3s Kubelet Image Garbage Collection (ImageGC) pruned the unpinned local custom EE image when root disk usage hit `85%`, and the Inventory Source was assigned the custom EE instead of AWX's default EE | 
| 3 | GitHub Actions / AWX CI/CD & Ansible | Slow CI/CD runs, unnecessary runner startups, fleet-wide job execution on single-host edits, and default sequential Ansible execution | Workflow lacked `paths:` filters, unconditionally ran AWX Inventory Syncs, passed only `job_tags` without a dynamic host `limit`, and repo lacked an `ansible.cfg` for parallelism (`forks`, `strategy = free`) and `gathering = explicit` | 

## 1. Legacy Cisco IOS SSH Key Exchange Failure (`no acceptable kex algorithm`)

### Error Output

```text
[WARNING]: ansible-pylibssh not installed, falling back to paramiko
fatal: [192.168.50.186]: FAILED! => {"changed": false, "msg": "Incompatible ssh peer (no acceptable kex algorithm)"}
```

![Legacy Cisco IOS SSH key exchange error](./assets/ansible-pylibssh.png)

### Root Cause

By default, Ansible AWX's built-in Execution Environment (`awx-ee`) does not include the `ansible-pylibssh` package. Without it, Ansible automatically falls back to `paramiko` for SSH connections, which rejects the legacy SSH key exchange (`kex`) algorithms and ciphers used by older Cisco IOS images running in EVE-NG.

### Solution: Bake a Custom Cisco Execution Environment with Podman

To fix this cleanly at the container level—without hardcoding `pre_tasks` or SSH flags in every playbook—build a custom Execution Environment with `ansible-pylibssh`, the `cisco.ios` collection, and legacy SSH algorithm support baked in.

#### 1. Install Podman

```bash
sudo apt update && sudo apt install -y podman
```

*Verification:* Run `podman --version` to confirm Podman is installed.

#### 2. Create the `Dockerfile` and Build the Custom Image

Create a build directory, generate the `Dockerfile` with `ansible-pylibssh` and container-level legacy SSH settings, and build the image:

```bash
mkdir -p ~/custom-ee && cd ~/custom-ee

cat << 'EOF' > Dockerfile
FROM quay.io/ansible/awx-ee:latest

USER root

# 1. Install ansible-pylibssh for Cisco IOS SSH support
RUN pip3 install --no-cache-dir ansible-pylibssh

# 2. Ensure UID 1000 has a valid home directory so libssh reads ~/.ssh/config
RUN grep -q ":1000:" /etc/passwd || echo "runner:x:1000:0:runner:/home/runner:/bin/bash" >> /etc/passwd && \
    mkdir -p /home/runner/.ssh && \
    printf "Host *\n    KexAlgorithms +diffie-hellman-group14-sha1\n    HostKeyAlgorithms +ssh-rsa\n    PubkeyAcceptedAlgorithms +ssh-rsa\n    StrictHostKeyChecking no\n    UserKnownHostsFile /dev/null\n" | tee /etc/ssh/ssh_config.d/99-legacy-cisco.conf /home/runner/.ssh/config && \
    chown -R 1000:0 /home/runner && \
    chmod 700 /home/runner/.ssh && \
    chmod 600 /home/runner/.ssh/config

# 3. Pre-install Cisco IOS collection globally
RUN ansible-galaxy collection install cisco.ios ansible.netcommon -p /usr/share/ansible/collections

# 4. Bake SSH environment variables globally into the container
ENV HOME=/home/runner \
    ANSIBLE_SSH_ARGS="-o KexAlgorithms=+diffie-hellman-group14-sha1 -o HostKeyAlgorithms=+ssh-rsa -o PubkeyAcceptedAlgorithms=+ssh-rsa"

USER 1000
EOF

sudo podman build -t localhost/awx-ee-cisco:latest .
```

*Verification:* Confirm `ansible-pylibssh` and the SSH algorithm config are baked into the image:

```bash
sudo podman run --rm localhost/awx-ee-cisco:latest pip show ansible-pylibssh
sudo podman run --rm localhost/awx-ee-cisco:latest cat /home/runner/.ssh/config
```

#### 3. Import, Pin in K3s, and Clean Up Podman Storage

Import the image directly into K3s's local `containerd` store, **pin it** so K3s ImageGC never deletes it, and remove the duplicate Podman image to free up disk space:

```bash
# Import the custom image into K3s and pin it against ImageGC
sudo podman save localhost/awx-ee-cisco:latest | sudo k3s ctr images import -
sudo k3s ctr images label localhost/awx-ee-cisco:latest io.cri-containerd.pinned=pinned

# Clean up local Podman build images
sudo podman rmi -f localhost/awx-ee-cisco:latest
sudo podman image prune -f
```

*Verification:* Confirm the image is registered and pinned in K3s, and Podman storage is clean:

```bash
sudo k3s crictl images | grep awx-ee-cisco
sudo k3s ctr images ls | grep awx-ee-cisco
sudo podman images
```

*(Expected output: `localhost/awx-ee-cisco:latest` appears in `k3s ctr images ls` with `io.cri-containerd.pinned=pinned`, and `podman images` shows no leftover images.)*

#### 4. Assign the Custom EE in AWX

1. Open the **AWX Web UI** (`http://<your-server-ip>:32000`) and go to **Administration** → **Execution Environments** → **Add**.
2. Configure the Execution Environment:
   * **Name:** `Custom Cisco EE`
   * **Image:** `localhost/awx-ee-cisco:latest`
   * **Pull:** `Never` *(instructs K3s to use the locally imported image rather than pulling from a remote registry)*
3. Click **Save**.
4. Open your Cisco **Job Template** (e.g., `set_hostname`), select `Custom Cisco EE` under **Execution Environment**, and click **Save**.

*Verification:* Re-run the Job Template—the `ansible-pylibssh` fallback warning disappears and the task completes cleanly against the legacy Cisco IOS router without requiring playbook `pre_tasks`.

## 2. Custom EE Disappears & Inventory Sync Fails (`ErrImageNeverPull`)

### Error Output

```text
# AWX Inventory Sync failure:
Failed to JSON parse a line from worker stream. Error: Expecting value: line 1 column 1 (char 0) Line with invalid JSON data: b''
# Execution Environment: Missing resource

# K3s Job Pod event:
Error creating pod: timed out waiting for the condition, ErrImageNeverPull
```

![AWX Inventory Sync missing custom EE error](./assets/9.1.png)

### Root Cause

1. **K3s Kubelet Image Garbage Collection (ImageGC):** AWX Execution Environment pods are ephemeral and only exist while a job is running. When the Ubuntu VM's root filesystem (`/`) hits K3s's default `85%` `imageGCHighThresholdPercent` (common after adding Prometheus, Grafana, and a 3-node Vault Raft cluster), Kubelet treats unpinned local custom EE images as unused and automatically deletes them. Because the AWX EE is configured with **Pull: Never**, subsequent jobs fail with `ErrImageNeverPull`.
2. **Inventory Sync Using Custom EE:** Project Syncs always run on AWX's built-in **Control Plane Execution Environment** (which is why Project Sync succeeds), whereas an Inventory Source explicitly assigned to a custom EE fails as soon as that custom image is pruned.

### Diagnostic Checks

Confirm ImageGC triggered and check whether the custom EE image is missing from K3s:

```bash
# 1. Check root disk usage
df -h /

# 2. Check K3s logs for ImageGC events
sudo journalctl -u k3s --since "24 hours ago" | grep -iE "imagegc|garbage|evict|diskpressure|freed" | tail -n 20

# 3. Check if the custom EE image exists in K3s containerd
sudo k3s ctr images ls | grep -iE "cisco|juniper|multivendor"
```

### Permanent Solution

#### 1. Rebuild (or Re-Import) and Permanently Pin the Custom EE in K3s

Build your multi-vendor EE with Podman (`~/custom-ee/Dockerfile`), import it into K3s, and apply the `io.cri-containerd.pinned=pinned` label so Kubelet ImageGC will **never** prune it:

```bash
cd ~/custom-ee
sudo podman build -t localhost/awx-ee-multivendor:latest .

# Import into K3s containerd and pin against ImageGC
sudo podman save localhost/awx-ee-multivendor:latest | sudo k3s ctr images import -
sudo k3s ctr images label localhost/awx-ee-multivendor:latest io.cri-containerd.pinned=pinned
```

*Verification:* Confirm `io.cri-containerd.pinned=pinned` appears at the end of the line:

```bash
sudo k3s ctr images ls | grep awx-ee-multivendor
```

#### 2. Reclaim Disk Space from Podman & Systemd Logs

Because K3s stores its own independent copy inside `/var/lib/rancher/k3s/agent/containerd`, safely remove Podman's duplicate copy and cap journal logs *(match `sudo` to whichever user ran `podman build`)*:

```bash
sudo podman rmi -f localhost/awx-ee-multivendor:latest
sudo podman image prune -f
sudo journalctl --vacuum-size=100M
```

*(Optional — Expand Ubuntu LVM if unallocated space exists):*

```bash
sudo vgs
# If VFree shows available space:
sudo lvextend -l +100%FREE /dev/mapper/ubuntu--vg-ubuntu--lv
sudo resize2fs /dev/mapper/ubuntu--vg-ubuntu--lv
df -h /
```

#### 3. Use AWX's Default EE for Project & Inventory Syncs

1. Open **Resources** → **Inventories** → **`Git-SOT-Inventory`** → **Sources** → **`GitHub-Hosts-INI`** → **Edit**.
2. Leave **Execution Environment** **blank** so inventory syncs use AWX's built-in `Control Plane Execution Environment` rather than your custom network EE.
3. Click **Save** and trigger a **Sync**.
4. Keep your custom EE (`localhost/awx-ee-multivendor:latest`, **Pull: Never**) assigned strictly to your network **Job Templates** (`Master-Network-Deploy`, `BreakGlass-Network-Deploy`).

> **Lesson Learned:**
>
> * Always pin locally imported AWX Execution Environment images in K3s (`io.cri-containerd.pinned=pinned`) so Kubelet Image Garbage Collection does not automatically prune them at 85% disk usage and cause `ErrImageNeverPull`.
> * Always use the AWX default `Control Plane Execution Environment` to sync repos and inventories from GitHub—do not rely on a Custom EE for Source of Truth syncs.

## 3. CI/CD Pipeline Runtime, Blast Radius & Ansible Execution Tuning

### Symptom / Bottleneck

Every push to `main`—including documentation updates—triggered the self-hosted GitHub Actions runner, ran OPA policy checks, unconditionally synced the AWX inventory, and launched the AWX Job Template against **all** devices in the inventory even when only a single router's `host_vars` file was modified. Additionally, without an `ansible.cfg` in the repository, AWX ran Ansible with built-in defaults (`config file = None`, `forks = 5`, `linear` strategy, and implicit fact gathering).

### Root Cause

1. **No Path Filters:** The workflow trigger used `on: push: branches: [main]` without `paths:`, causing unrelated commits (`README.md`, `TROUBLESHOOTING.md`) to spin up CI runs.
2. **Unconditional Inventory Sync:** `trigger-awx.yml` always called `sync_and_wait "inventory_sources" ...` on every run, adding 15–30 seconds of overhead even when `inventory/` was untouched (e.g., `playbooks/`-only or `site.yml` edits).
3. **Missing Dynamic Host `limit`:** The workflow extracted `job_tags` from `git diff` but did not extract modified hostnames from `inventory/host_vars/<host>/`, so AWX ran the changed tag across the entire fleet.
4. **Missing Repo-Level `ansible.cfg`:** AWX defaulted to `forks = 5` and `linear` strategy, limiting multi-device parallelism and lacking per-task timing visibility.

### Solution: Narrow the Blast Radius, Skip Unnecessary Syncs & Tune Ansible

#### 1. Add Path-Based Workflow Triggers

Update `.github/workflows/trigger-awx.yml` to only trigger when automation, inventory, or policy files change:

```yaml
on:
  push:
    branches: [main]
    paths:
      - 'playbooks/**'
      - 'inventory/**'
      - 'policies/**'
```

#### 2. Compute Dynamic Host `limit` & Conditional Inventory Sync

Parse `git diff` to:

* Set `LIMIT` **only** when all modified files are under `inventory/host_vars/<host>/` (if `playbooks/` or `inventory/group_vars/` change, leave `LIMIT` empty so the full fleet updates).
* Trigger AWX Inventory Sync **whenever** any file under `inventory/` (`hosts.ini`, `group_vars/`, or `host_vars/`) changes, because AWX caches `host_vars` in Postgres during Inventory Sync and skips refreshing them if only Project Sync runs.

```bash
ALL_CHANGED=$(git diff --name-only HEAD~1 HEAD || true)

CHANGED_FILES=$(echo "$ALL_CHANGED" \
  | grep -E '^(playbooks/|inventory/host_vars/[^/]+/|inventory/group_vars/all/).*\.yml$' || true)
TAGS=$(echo "$CHANGED_FILES" | xargs -r -n1 basename | sed 's/\.yml$//' | sort -u | paste -sd, -)

# Compute dynamic limit ONLY if no playbooks or group_vars changed
GLOBAL_CHANGES=$(echo "$CHANGED_FILES" | grep -E '^(playbooks/|inventory/group_vars/)' || true)
if [ -z "$GLOBAL_CHANGES" ]; then
  LIMIT=$(echo "$CHANGED_FILES" \
    | grep -E '^inventory/host_vars/[^/]+/' \
    | cut -d'/' -f3 \
    | sort -u \
    | paste -sd, -)
else
  LIMIT=""
fi

# Trigger inventory sync whenever any file under inventory/ changes (hosts.ini, group_vars, or host_vars)
NEED_INV_SYNC=$(echo "$ALL_CHANGED" | grep -E '^inventory/' || true)
```

Then conditionally sync the inventory and pass `limit` to the AWX launch API:

```bash
sync_and_wait "projects" "$PROJECT_ID" "project_updates" "Project sync"

if [ -n "$NEED_INV_SYNC" ]; then
  sync_and_wait "inventory_sources" "$SOURCE_ID" "inventory_updates" "Inventory sync"
else
  echo "No inventory changes. Skipping Inventory sync."
fi

if [ -n "$LIMIT" ]; then
  PAYLOAD="{\"job_tags\": \"${TAGS}\", \"limit\": \"${LIMIT}\"}"
else
  PAYLOAD="{\"job_tags\": \"${TAGS}\"}"
fi

awx_api -X POST "${AWX_URL}/api/v2/job_templates/${TEMPLATE_ID}/launch/" \
  -H "Content-Type: application/json" \
  -d "$PAYLOAD"
```

#### 3. Enable "Prompt on launch" for Limit in AWX

1. Open **Resources** → **Templates** in the AWX Web UI.
2. Edit both your **Primary** (`17`) and **Break-Glass** (`21`) Job Templates.
3. Check **Prompt on launch** next to the **Limit** field and click **Save**.

*Verification:* Edit a playbook file such as `playbooks/hostname.yml` and push to `main`—GitHub Actions logs `No inventory changes. Skipping Inventory sync.`. Edit a single host file such as `inventory/host_vars/JR1/hostname.yml` and push to `main`—GitHub Actions runs `Inventory sync`, launches with `tags: hostname | limit: JR1`, and the AWX API response returns `"ignored_fields":{}`.

#### 4. Add `ansible.cfg` at the Repository Root

Create `ansible.cfg` in the root of your Git repository so AWX automatically loads it at `/runner/project/ansible.cfg`:

```ini
[defaults]
forks = 25
strategy = free
gathering = explicit
host_key_checking = False
callbacks_enabled = profile_tasks
```

* **`forks = 25`:** Configures up to 25 devices in parallel *(leave the **Forks** field at `0` on AWX Job Templates so the UI does not override `ansible.cfg`)*.
* **`strategy = free`:** Allows faster devices to progress through tasks without waiting on slower devices.
* **`gathering = explicit`:** Disables implicit `gather_facts` globally unless a playbook explicitly requests it.
* **`callbacks_enabled = profile_tasks`:** Outputs a per-task timing summary at the end of every AWX job.

*Verification:* Temporarily set Job Template **Verbosity** to `2 (More Verbose)` (`-vv`) and launch a job—the header confirms `config file = /runner/project/ansible.cfg`, and the job summary prints per-task execution times.

> **Lesson Learned:**
>
> * Always check **Prompt on launch** for the **Limit** field on AWX Job Templates; otherwise, AWX silently ignores the `"limit"` key in API launch payloads and runs against all hosts.
> * Combining `paths:` filters, conditional inventory syncs, and dynamic `host_vars` limits keeps CI/CD runs fast and minimizes blast radius in multi-device environments.
> * Keeping `ansible.cfg` in the repo root gives version-controlled control over `forks`, `strategy = free`, `gathering = explicit`, and `profile_tasks` without modifying the Execution Environment image.
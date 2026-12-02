# Setup & Implementation Guide

## 1. Install Ansible AWX on K3s

### 1.1 Update the System

```bash
sudo apt update && sudo apt upgrade -y
```

### 1.2 Install K3s

```bash
curl -sfL https://get.k3s.io | sh -
```

### 1.3 Grant Non-Root User Access to K3s Config

```bash
sudo chown $USER:$USER /etc/rancher/k3s/k3s.yaml
echo 'export KUBECONFIG=/etc/rancher/k3s/k3s.yaml' >> ~/.bashrc
source ~/.bashrc
```

### 1.4 Verify the Kubernetes Cluster

```bash
kubectl version
kubectl get nodes
kubectl get pods -A
```

### 1.5 Install Kustomize

```bash
curl -s "https://raw.githubusercontent.com/kubernetes-sigs/kustomize/master/hack/install_kustomize.sh" | bash
sudo mv kustomize /usr/local/bin
```

### 1.6 Create the Deployment Directory

```bash
mkdir -p ~/awx-deploy && cd ~/awx-deploy
```

### 1.7 Create `kustomization.yaml`

Create `kustomization.yaml` to deploy the AWX Operator (`2.19.1`):

```bash
cat << 'EOF' > kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: awx

resources:
  - github.com/ansible/awx-operator/config/default?ref=2.19.1

images:
  - name: quay.io/ansible/awx-operator
    newTag: 2.19.1
  - name: gcr.io/kubebuilder/kube-rbac-proxy
    newName: quay.io/brancz/kube-rbac-proxy
    newTag: v0.15.0
EOF
```

### 1.8 Deploy the AWX Operator

```bash
kubectl apply -k .
```

### 1.9 Verify the Operator Pod is Running

```bash
kubectl get pods -n awx
```

*(Wait until `awx-operator-controller-manager` shows `2/2 Running` before continuing.)*

### 1.10 Create the AWX Instance (`awx-demo.yaml`)

```bash
cat << 'EOF' > awx-demo.yaml
---
apiVersion: awx.ansible.com/v1beta1
kind: AWX
metadata:
  name: awx-demo
spec:
  service_type: nodeport
  nodeport_port: 32000
EOF
```

### 1.11 Add the AWX Instance to `kustomization.yaml`

Update `kustomization.yaml` to include `awx-demo.yaml`:

```bash
cat << 'EOF' > kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - github.com/ansible/awx-operator/config/default?ref=2.19.1
  - awx-demo.yaml

images:
  - name: quay.io/ansible/awx-operator
    newTag: 2.19.1
  - name: gcr.io/kubebuilder/kube-rbac-proxy
    newName: quay.io/brancz/kube-rbac-proxy
    newTag: v0.15.0

namespace: awx
EOF
```

### 1.12 Apply the Updated Configuration

```bash
kubectl apply -k .
```

### 1.13 Monitor AWX Pod Deployment

```bash
kubectl get pods -n awx -w
```

*(Wait until `awx-demo-postgres`, `awx-demo-task`, and `awx-demo-web` all reach `Running`—this usually takes 3–5 minutes.)*

### 1.14 Watch Operator Deployment Logs (Optional)

```bash
kubectl logs -f deployment/awx-operator-controller-manager -c awx-manager -n awx
```

### 1.15 Retrieve the Default `admin` Password

```bash
kubectl get secret awx-demo-admin-password -n awx -o jsonpath="{.data.password}" | base64 --decode ; echo
```

### 1.16 Access the AWX Web UI

* **URL:** `http://<your-server-ip>:32000`
* **Username:** `admin`
* **Password:** *(Output from Step 1.15)*

> [← Back to Project Overview](./README.md)

## 2. GitHub SSH Authentication & AWX Project Auto-Sync

### 2.1 Generate an SSH Key Pair on the AWX Server

Create an `ed25519` SSH key without a passphrase so AWX can pull from GitHub automatically:

```bash
ssh-keygen -t ed25519 -C "awx-github-deploy" -f ~/.ssh/awx_github_key -N ""
```

Display and copy both keys:

```bash
# Public key (paste into GitHub)
cat ~/.ssh/awx_github_key.pub

# Private key (paste into AWX)
cat ~/.ssh/awx_github_key
```

### 2.2 Add the Public Key to GitHub (Deploy Key)

1. Open your private repo on **GitHub** → **Settings** → **Deploy keys** → **Add deploy key**.
2. Enter a title (e.g., `AWX Server Read-Only`).
3. Paste `~/.ssh/awx_github_key.pub` into **Key**.
4. Leave **Allow write access** unchecked (AWX only needs read access).
5. Click **Add key**.

*(Optional)* Test SSH from the AWX server:

```bash
ssh -i ~/.ssh/awx_github_key -T git@github.com
```

### 2.3 Create a Source Control Credential in AWX

1. Log in to the **AWX Web UI** (`http://<your-server-ip>:32000`).
2. Go to **Resources** → **Credentials** → **Add**.
3. Fill in:
   * **Name:** `GitHub SSH Key`
   * **Credential Type:** `Source Control`
   * **SCM Private Key:** Paste the full contents of `~/.ssh/awx_github_key`.
4. Click **Save**.

### 2.4 Link the GitHub Repository as an AWX Project

1. Go to **Resources** → **Projects** → **Add**.
2. Configure:
   * **Name:** `Network-Automation-SOT`
   * **Source Control Type:** `Git`
   * **Source Control URL:** `git@github.com:<your-username>/<your-private-repo>.git`
   * **Source Control Branch/Tag/Commit:** `main`
   * **Source Control Credential:** `GitHub SSH Key`
   * **Options:** Check **Update Revision on Launch**
3. Click **Save**.

*Verification:* Confirm the Project Sync job finishes **Successful** (green) under **Views** → **Jobs**.

> [← Back to Project Overview](./README.md)

## 3. Run Playbook Manually Using Target Device Local Credentials

In this step, we push a simple `set_hostname.yml` playbook to GitHub, add the router and local credentials in AWX, and run the job using the **Default Execution Environment** to see the legacy Cisco IOS SSH error before fixing it with a custom EE.

### 3.1 Push `set_hostname.yml` to GitHub

```bash
mkdir -p playbooks

cat << 'EOF' > playbooks/set_hostname.yml
---
- name: Configure Cisco IOS Hostname
  hosts: cisco_routers
  gather_facts: false

  tasks:
    - name: Merge the hostname configuration on the router
      cisco.ios.ios_hostname:
        config:
          hostname: R1-AUTOMATED
        state: merged
EOF

git add playbooks/set_hostname.yml
git commit -m "feat: add initial Cisco IOS set_hostname playbook"
git push origin main
```

### 3.2 Create a Machine Credential in AWX

1. Go to **Resources** → **Credentials** → **Add**.
2. Enter the router's local login details:
   * **Name:** `Cisco Local Credentials`
   * **Credential Type:** `Machine`
   * **Username:** `<router-local-username>` *(e.g., `admin`)*
   * **Password:** `<router-local-password>`
   * **Privilege Escalation Method:** `enable` *(if needed)*
   * **Privilege Escalation Password:** `<router-enable-password>` *(if needed)*
3. Click **Save**.

### 3.3 Create an Inventory, Group, and Host in AWX

The AWX group name **must match** `hosts: cisco_routers` in `set_hostname.yml`.

1. Go to **Resources** → **Inventories** → **Add** → **Add inventory** → Name: `EVE-NG Lab Inventory` → **Save**.
2. Open the **Groups** tab → **Add** → Name: `cisco_routers` → **Save**.
3. Open `cisco_routers` → **Hosts** → **Add** → **Add new host**:
   * **Name:** `R1`
   * **Variables (YAML):**
     ```yaml
     ansible_network_os: cisco.ios.ios
     ansible_connection: ansible.netcommon.network_cli
     ansible_become: yes
     ansible_become_method: enable
     ```
   * Click **Save**.

### 3.4 Create and Launch the Job Template

1. Go to **Resources** → **Templates** → **Add** → **Add job template**.
2. Fill in:
   * **Name:** `Test - Set Hostname (Local Auth)`
   * **Job Type:** `Run`
   * **Inventory:** `EVE-NG Lab Inventory`
   * **Project:** `Network-Automation-SOT`
   * **Execution Environment:** `Default execution environment`
   * **Playbook:** `playbooks/set_hostname.yml`
   * **Credentials:** `Cisco Local Credentials`
3. Click **Save**, then click **Launch**.

### 3.5 Expected Failure & Fix

Older Cisco IOS images in EVE-NG fail the SSH handshake under the Default EE:

> **Fix:** Follow [**1. Legacy Cisco IOS SSH Key Exchange Failure (`no acceptable kex algorithm`)**](./TROUBLESHOOTING.md#1-legacy-cisco-ios-ssh-key-exchange-failure-no-acceptable-kex-algorithm) in `TROUBLESHOOTING.md` to build a custom EE, assign it to this template, and re-run the job.

*Verification:* After assigning the custom EE and re-launching, the job finishes **Successful** and `show running-config | include hostname` on the router shows `hostname R1-AUTOMATED`.

> [← Back to Project Overview](./README.md)

## 4. Configure TARANAC (TACACS+) and Verify Direct SSH Authentication

Before connecting AWX to TACACS+, we set up **TARANAC** (deployed via OVA), configure AAA on the Cisco router, and test direct SSH login from the Ubuntu VM.

> **Prerequisite:** Deploy the official TARANAC OVA from [**taranac.pro/download**](https://taranac.pro/download/) with L3 reachability to EVE-NG and AWX.

### 4.1 Configure TARANAC Web UI

Log in to `https://<TARANAC_SERVER_IP>` and complete these six steps:

1. **Create User** (`INFRASTRUCTURE` → `Identity` → `Users` → `New User`): `tacacs_admin` with email and password.
2. **Create Group** (`INFRASTRUCTURE` → `Identity` → `Groups` → `New Group`): `Network-Admins`, toggle **Admin group** ON, set **Enable Password → Mode** to `Login Password`, and add `tacacs_admin`.
3. **Create Network Object** (`INFRASTRUCTURE` → `Network` → `Network Objects` → `New Network Object`): `R1-IP`, `Host (single IP)`, `192.168.50.186`.
4. **Create Device Group** (`INFRASTRUCTURE` → `Network` → `Device Groups` → `New Device Group`): `Cisco-Routers` with your shared **TACACS+ Key**.
5. **Create Device** (`INFRASTRUCTURE` → `Network` → `Devices` → `New Device`): `R1`, link `R1-IP` and `Cisco-Routers`, enable **TACACS+** only, and set the same **TACACS+ Key**.
6. **Create AAA Policy** (`AAA` → `Policies` → `Policy Table` → `New Policy Rule`): match `tacacs_admin` / `Network-Admins`, `R1` / `Cisco-Routers`, and your source network; set **TACACS+ Profile** to `General Full Access (priv 15)`.

### 4.2 Configure TACACS+ AAA on the Cisco IOS Router

> **Reference:** Official [TARANAC Cisco IOS / IOS-XE Configuration Guide](https://taranac.pro/docs/devices/cisco-ios/)

Always keep `local` as a fallback method so you do not get locked out if TARANAC is unreachable:

```ios
enable
configure terminal

hostname R1
no ip domain lookup
ip domain name test.com

service password-encryption
password encryption aes

enable secret P@ssw0rd123
username admin privilege 15 secret P@ssw0rd123

crypto key generate rsa modulus 2048
ip tacacs source-interface <source-interface>
ip ssh version 2

aaa new-model

tacacs server TARANAC-01
 address ipv4 <tacacs-server-ip>
 key <tacacs-secret>

aaa group server tacacs+ TARANAC-GRP
 server name TARANAC-01

aaa authentication login default group TARANAC-GRP local
aaa authentication login CONSOLE local
aaa authentication enable default group TARANAC-GRP enable

aaa authorization config-commands
aaa authorization exec default group TARANAC-GRP local
aaa authorization commands 0  default group TARANAC-GRP local
aaa authorization commands 1  default group TARANAC-GRP local
aaa authorization commands 15 default group TARANAC-GRP local

aaa accounting exec default start-stop group TARANAC-GRP
aaa accounting commands 0  default start-stop group TARANAC-GRP
aaa accounting commands 1  default start-stop group TARANAC-GRP
aaa accounting commands 15 default start-stop group TARANAC-GRP

line vty 0 4
 login authentication default
 transport input ssh
```

### 4.3 Verify Direct TACACS+ Authentication

1. **Test from the router:**
   ```ios
   R1# test aaa group TARANAC-GRP tacacs_admin <tacacs-user-password> legacy
   ```
   *Expected:* `User was successfully authenticated.`

2. **Allow legacy SSH algorithms on Ubuntu for the lab subnet (`192.168.50.*`) and test SSH:**
   ```bash
   mkdir -p ~/.ssh && chmod 700 ~/.ssh

   cat << 'EOF' >> ~/.ssh/config
   Host 192.168.50.*
       KexAlgorithms +diffie-hellman-group1-sha1,diffie-hellman-group14-sha1,diffie-hellman-group-exchange-sha1
       HostKeyAlgorithms +ssh-rsa
       PubkeyAcceptedAlgorithms +ssh-rsa
       Ciphers +aes128-cbc,3des-cbc,aes192-cbc,aes256-cbc
   EOF

   chmod 600 ~/.ssh/config
   ssh tacacs_admin@192.168.50.186
   ```

*Verification:* You land at `R1#` with `show privilege` returning `15`, and **TARANAC → AAA Logs** shows a **PASS** entry for `tacacs_admin`.

> [← Back to Project Overview](./README.md)

## 5. Verify AWX Job Template Authentication via TACACS+

Now we switch AWX from local router credentials to the TARANAC account.

### 5.1 Create a TACACS+ Machine Credential in AWX

1. Go to **Resources** → **Credentials** → **Add**.
2. Set **Name:** `Cisco TACACS+ Credentials`, **Credential Type:** `Machine`, **Username:** `tacacs_admin`, and **Password:** `<tacacs-user-password>`.
3. Click **Save**.

### 5.2 Update and Launch the Job Template

1. Open your Job Template → **Edit**.
2. Replace `Cisco Local Credentials` with `Cisco TACACS+ Credentials`, confirm **Execution Environment** is `Custom Cisco EE`, and click **Save**.
3. Click **Launch**.

*Verification:* The job finishes **Successful** (green), and **TARANAC → LOGGING & REPORTS → AAA Logs** shows both a **PASS** login and command accounting logs for `tacacs_admin`.

> [← Back to Project Overview](./README.md)

## 6. Configure GitHub Webhooks with ngrok HTTPS Tunnel

To test automatic triggering on `git push`, we temporarily expose AWX (`:32000`) with **ngrok** so GitHub Webhooks can reach it.

### 6.1 Install and Start `ngrok`

```bash
wget https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz
sudo tar xvzf ./ngrok-v3-stable-linux-amd64.tgz -C /usr/local/bin
ngrok config add-authtoken <NGROK_AUTHTOKEN>
ngrok http 32000
```

### 6.2 Enable GitHub Webhooks in AWX

1. Open AWX using your `ngrok` HTTPS URL (`https://<random-id>.ngrok-free.app`).
2. Edit your Job Template → check **Enable Webhook** → set **Webhook Service** to `GitHub` → **Save**.
3. Copy the generated **Webhook URL** and **Webhook Key**.

### 6.3 Add the Webhook in GitHub

1. Go to **Settings** → **Webhooks** → **Add webhook**.
2. Paste the **Webhook URL** (`https://<random-id>.ngrok-free.app/api/v2/job_templates/<id>/github/`), set **Content type** to `application/json`, paste the **Webhook Key** into **Secret**, select `Just the push event`, and click **Add webhook**.

### 6.4 Test on `git push`

```bash
git add playbooks/set_hostname.yml
git commit -m "test: trigger AWX Job Template via GitHub Webhook and ngrok"
git push origin main
```

*Verification:* GitHub **Recent Deliveries** shows `202 Accepted` and AWX launches the job automatically.

> **Limitation:** Free `ngrok` URLs change on every restart, and webhooks fire on *every* push. We replace this with a local GitHub Self-Hosted Runner in **Section 7**.

> [← Back to Project Overview](./README.md)

## 7. Deploy GitHub Self-Hosted Runner and Configure Selective GitHub Actions (CI/CD)

To remove `ngrok` and trigger AWX over the local LAN only when relevant files change, we install a **GitHub Self-Hosted Runner** on the AWX VM.

### 7.1 Install the Self-Hosted Runner on the AWX VM

1. In GitHub, go to **Settings** → **Actions** → **Runners** → **New self-hosted runner** (**Linux** / **x64**).
2. Run the setup commands on your AWX VM:
   ```bash
   mkdir -p ~/actions-runner && cd ~/actions-runner
   curl -o actions-runner-linux-x64.tar.gz -L <GITHUB_RUNNER_DOWNLOAD_URL>
   tar xzf ./actions-runner-linux-x64.tar.gz
   ./config.sh --url https://github.com/<your-username>/<your-repo> --token <REGISTRATION_TOKEN>

   sudo ./svc.sh install
   sudo ./svc.sh start
   sudo ./svc.sh status
   ```

*Verification:* The runner shows **Idle** (green) under **Settings** → **Actions** → **Runners**.

### 7.2 Create a Local Bot User, API Token, and GitHub Secrets

Use a dedicated local AWX bot user with **Execute-only** permissions so CI/CD keeps working even if LLDAP is down:

1. In AWX (**Access** → **Users** → **Add**), create **`github-actions-bot`** (`Normal User`, Organization: `NetworkAutomation`).
2. On your Job Template(s), open **Access** → **Add** → grant `github-actions-bot` the **`Execute`** role.
3. Under `github-actions-bot` → **Tokens** → **Add**, create a **`Write`** token and copy it.
4. In GitHub (**Settings** → **Secrets and variables** → **Actions**), add:
   * `AWX_BASE_URL`: `http://<your-server-ip>:32000`
   * `AWX_API_TOKEN`: `<github-actions-bot-api-token>`

### 7.3 Create the Initial Matrix Workflow

```bash
mkdir -p .github/workflows

cat << 'EOF' > .github/workflows/trigger-awx.yml
name: Trigger AWX on Modified Playbook

on:
  push:
    branches: [main]

jobs:
  trigger:
    runs-on: self-hosted
    strategy:
      fail-fast: false
      matrix:
        include:
          - playbook: playbooks/set_hostname.yml
            template_id: 12

    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 2

      - name: Check and launch ${{ matrix.playbook }} (Template ${{ matrix.template_id }})
        run: |
          if git diff --name-only HEAD~1 HEAD | grep -qx "${{ matrix.playbook }}"; then
            echo "Change detected in ${{ matrix.playbook }} – launching AWX template ${{ matrix.template_id }}..."
            curl -fsS -X POST "${{ secrets.AWX_BASE_URL }}/api/v2/job_templates/${{ matrix.template_id }}/launch/" \
              -H "Authorization: Bearer ${{ secrets.AWX_API_TOKEN }}" \
              -H "Content-Type: application/json"
          else
            echo "No changes in ${{ matrix.playbook }} – skipping."
          fi
EOF

git add .github/workflows/trigger-awx.yml
git commit -m "ci: add matrix-based AWX trigger workflow for self-hosted runner"
git push origin main
```

*Verification:* Stop `ngrok` and remove the old GitHub Webhook. Editing `README.md` skips AWX; editing `playbooks/set_hostname.yml` launches Template `12` over the LAN.

> [← Back to Project Overview](./README.md)

## 8. Migrate to Modular Git-Backed Source of Truth

We move all inventory and device variables into Git (`hosts.ini`, `group_vars`, and `host_vars`) so playbooks stay reusable and AWX syncs its inventory directly from GitHub.

### 8.1 Create the Inventory Structure

```bash
mkdir -p inventory/group_vars inventory/host_vars/CR1

cat << 'EOF' > inventory/hosts.ini
[cisco_routers]
CR1 ansible_host=192.168.50.186
EOF

cat << 'EOF' > inventory/group_vars/cisco_routers.yml
---
ansible_network_os: cisco.ios.ios
ansible_connection: ansible.netcommon.network_cli
EOF

cat << 'EOF' > inventory/host_vars/CR1/hostname.yml
---
router_hostname: CR1-SOT-PROD
EOF

cat << 'EOF' > inventory/host_vars/CR1/loopback_interfaces.yml
---
loopback_interfaces:
  - name: Loopback0
    description: Managed by Ansible SOT
    ipv4: 10.100.100.1 255.255.255.255
EOF
```

### 8.2 Make Playbooks Variable-Driven

```bash
cat << 'EOF' > playbooks/set_hostname.yml
---
- name: Configure Cisco IOS Hostname from Source of Truth
  hosts: cisco_routers
  gather_facts: false

  tasks:
    - name: Merge hostname configuration on the router
      cisco.ios.ios_hostname:
        config:
          hostname: "{{ router_hostname }}"
        state: merged
EOF

cat << 'EOF' > playbooks/create_loopback.yml
---
- name: Configure Cisco IOS Loopback Interfaces from Source of Truth
  hosts: cisco_routers
  gather_facts: false

  tasks:
    - name: Configure loopback interface description and state
      cisco.ios.ios_interfaces:
        config:
          - name: "{{ item.name }}"
            description: "{{ item.description }}"
            enabled: true
        state: merged
      loop: "{{ loopback_interfaces }}"

    - name: Configure loopback IPv4 address
      cisco.ios.ios_l3_interfaces:
        config:
          - name: "{{ item.name }}"
            ipv4:
              - address: "{{ item.ipv4 }}"
        state: merged
      loop: "{{ loopback_interfaces }}"
EOF
```

### 8.3 Add a Git-Backed Inventory Source in AWX

1. Go to **Resources** → **Inventories** → **Add** → Name: `Git-SOT-Inventory` → **Save**.
2. Open **Sources** → **Add**:
   * **Name:** `GitHub-Hosts-INI`
   * **Source:** `Sourced from a Project`
   * **Project:** `Network-Automation-SOT`
   * **Inventory file:** `inventory/hosts.ini`
   * **Update options:** Check **Overwrite**, **Overwrite variables**, and **Update on launch**.
3. Save and click **Sync**, then assign `Git-SOT-Inventory` to your Job Templates.

*Verification:* `CR1` appears automatically under `Git-SOT-Inventory` → **Groups** → `cisco_routers` with its `group_vars` and `host_vars` loaded.

> [← Back to Project Overview](./README.md)

## 9. Multi-Vendor Support (Juniper Junos) and Custom Execution Environment

To manage both legacy **Cisco IOS** (SSH) and **Juniper Junos** (NETCONF via `juniper.device`), we build one **Custom Execution Environment (EE)** and import it into K3s.

> **Why `juniper.device`?** The older `junipernetworks.junos` collection is deprecated. `juniper.device` is officially maintained by Juniper and uses NETCONF/PyEZ (`junos-eznc`).

### 9.1 Build and Import the Multi-Vendor EE

```bash
mkdir -p ~/custom-ee && cd ~/custom-ee

cat << 'EOF' > Dockerfile
FROM quay.io/ansible/awx-ee:latest

USER root

RUN dnf install -y gcc python3-devel libxml2-devel libxslt-devel libssh-devel openssl-devel && \
    pip3 install --no-cache-dir --upgrade pip && \
    pip3 install --no-cache-dir ansible-pylibssh junos-eznc ncclient && \
    dnf clean all

RUN grep -q ":1000:" /etc/passwd || echo "runner:x:1000:0:runner:/home/runner:/bin/bash" >> /etc/passwd && \
    mkdir -p /home/runner/.ssh && \
    printf "Host *\n    KexAlgorithms +diffie-hellman-group14-sha1\n    HostKeyAlgorithms +ssh-rsa\n    PubkeyAcceptedAlgorithms +ssh-rsa\n    StrictHostKeyChecking no\n    UserKnownHostsFile /dev/null\n" | tee /etc/ssh/ssh_config /home/runner/.ssh/config && \
    chown -R 1000:0 /home/runner && \
    chmod 700 /home/runner/.ssh && \
    chmod 600 /home/runner/.ssh/config

RUN ansible-galaxy collection install cisco.ios juniper.device ansible.netcommon -p /usr/share/ansible/collections

ENV HOME=/home/runner \
    ANSIBLE_SSH_ARGS="-o KexAlgorithms=+diffie-hellman-group14-sha1 -o HostKeyAlgorithms=+ssh-rsa -o PubkeyAcceptedAlgorithms=+ssh-rsa"

USER 1000
EOF

sudo podman build -t localhost/awx-ee-multivendor:latest .
sudo podman save localhost/awx-ee-multivendor:latest | sudo k3s ctr images import -
sudo k3s ctr images label localhost/awx-ee-multivendor:latest io.cri-containerd.pinned=pinned
sudo podman rmi -f localhost/awx-ee-multivendor:latest
sudo podman image prune -f
```

*Verification:* `sudo k3s ctr images ls | grep awx-ee-multivendor` shows `io.cri-containerd.pinned=pinned` (this prevents Kubelet garbage collection from deleting your local image).

### 9.2 Register the Custom EE in AWX

1. Go to **Administration** → **Execution Environments** → **Add**.
2. Set **Name:** `Multi-Vendor Network EE`, **Image:** `localhost/awx-ee-multivendor:latest`, **Pull:** `Never` → **Save**.

### 9.3 Configure NETCONF and TACACS+ on Juniper (`JR1`)

```junos
configure

set system host-name JR1-CORE-SG
set system domain-name test.com
set interfaces em0 unit 0 family inet address 192.168.50.200/24

set system authentication-order [ tacplus password ]
set system root-authentication plain-text-password

set system tacplus-server 192.168.50.201 secret "tacacs-server-secret"
set system tacplus-server 192.168.50.201 source-address 192.168.50.200

set system accounting events login
set system accounting events change-log
set system accounting events interactive-commands
set system accounting destination tacplus server 192.168.50.201 secret "tacacs-server-secret"
set system accounting destination tacplus server 192.168.50.201 source-address 192.168.50.200

set system login user admin uid 2000
set system login user admin class super-user
set system login user admin authentication plain-text-password

set system login user remote full-name "TACACS+ Remote User"
set system login user remote uid 2001
set system login user remote class super-user

set system services ssh protocol-version v2
set system services netconf ssh

commit and-quit
```

*Verification:* `nc -zv 192.168.50.200 830` confirms NETCONF is reachable.

### 9.4 Add `JR1` to Inventory and Playbooks

```bash
mkdir -p inventory/host_vars/JR1

cat << 'EOF' >> inventory/hosts.ini

[juniper_routers]
JR1 ansible_host=192.168.50.200
EOF

cat << 'EOF' > inventory/group_vars/juniper_routers.yml
---
ansible_network_os: juniper.device.junos
ansible_connection: ansible.netcommon.netconf
EOF

cat << 'EOF' > inventory/host_vars/JR1/hostname.yml
---
router_hostname: JR1-SOT-PROD
EOF

cat << 'EOF' > inventory/host_vars/JR1/loopback_interfaces.yml
loopback_interfaces:
  - name: lo0
    description: Router-ID
    ipv4: 10.255.10.3/32
    unit: 0
EOF
```

Add the matching `juniper.device` tasks with `when: ansible_network_os == 'juniper.device.junos'` to your playbooks, commit, and push.

> [← Back to Project Overview](./README.md)

## 10. Refactor to Master `site.yml` and Dynamic Tag-Based CI/CD

Instead of creating a new AWX Job Template for every network feature, we route everything through one root `site.yml` file and one master AWX Job Template (`Master-Network-Deploy`). GitHub Actions reads `git diff`, extracts the changed feature names as Ansible tags, and passes them via `job_tags`.

### 10.1 Align Playbook Names and Create `site.yml`

```bash
git mv playbooks/set_hostname.yml playbooks/hostname.yml
git mv playbooks/create_loopback.yml playbooks/loopback_interfaces.yml

cat << 'EOF' > site.yml
---
- name: Configure Hostnames
  ansible.builtin.import_playbook: playbooks/hostname.yml
  tags:
    - hostname

- name: Configure Loopback Interfaces
  ansible.builtin.import_playbook: playbooks/loopback_interfaces.yml
  tags:
    - loopback_interfaces

- name: Configure NTP Servers
  ansible.builtin.import_playbook: playbooks/ntp.yml
  tags:
    - ntp
EOF
```

### 10.2 Create `Master-Network-Deploy` in AWX

1. Go to **Resources** → **Templates** → **Add** → **Add job template**.
2. Configure:
   * **Name:** `Master-Network-Deploy` (ID `17`)
   * **Inventory:** `Git-SOT-Inventory`
   * **Project:** `Network-Automation-SOT`
   * **Execution Environment:** `Multi-Vendor Network EE`
   * **Playbook:** `site.yml`
   * **Job Tags:** Leave blank and check **Prompt on launch**
3. Grant `github-actions-bot` the **`Execute`** role under **Access**.

### 10.3 Add Global Features (`inventory/group_vars/all/ntp.yml`)

For settings shared across all routers (like NTP), place files under `inventory/group_vars/all/` so GitHub Actions automatically triggers the matching tag (`ntp`) without duplicating variables per host.

> [← Back to Project Overview](./README.md)

## 11. Integrate LLDAP with TARANAC for Directory-Backed AAA

We deploy **LLDAP** on K3s and connect it to TARANAC so router accounts are managed in one central directory.

### 11.1 Deploy LLDAP on K3s

```bash
mkdir -p ~/lldap-k3s && cd ~/lldap-k3s

cat << 'EOF' > lldap.yaml
apiVersion: v1
kind: Namespace
metadata:
  name: lldap
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: lldap-data
  namespace: lldap
spec:
  accessModes:
    - ReadWriteOnce
  resources:
    requests:
      storage: 1Gi
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: lldap
  namespace: lldap
spec:
  replicas: 1
  selector:
    matchLabels:
      app: lldap
  template:
    metadata:
      labels:
        app: lldap
    spec:
      containers:
        - name: lldap
          image: lldap/lldap:stable
          ports:
            - containerPort: 3890
              name: ldap
            - containerPort: 17170
              name: http
          env:
            - name: TZ
              value: "Asia/Singapore"
            - name: LLDAP_JWT_SECRET
              value: "replace_with_random_32char_secret_1"
            - name: LLDAP_KEY_SEED
              value: "replace_with_random_32char_secret_2"
            - name: LLDAP_LDAP_BASE_DN
              value: "dc=lab,dc=local"
            - name: LLDAP_LDAP_USER_PASS
              value: "P@ssw0rd123"
          volumeMounts:
            - name: data
              mountPath: /data
      volumes:
        - name: data
          persistentVolumeClaim:
            claimName: lldap-data
---
apiVersion: v1
kind: Service
metadata:
  name: lldap
  namespace: lldap
spec:
  type: NodePort
  selector:
    app: lldap
  ports:
    - name: ldap
      port: 3890
      targetPort: 3890
      nodePort: 30389
    - name: http
      port: 17170
      targetPort: 17170
      nodePort: 31717
EOF

kubectl apply -f lldap.yaml
```

### 11.2 Create Groups & Accounts in LLDAP (`http://<AWX_VM_IP>:31717`)

1. Create group **`netadmins`**.
2. Create bind user **`taranac_bind`** and add it to **`lldap_strict_readonly`**.
3. Create router user **`awx_ldap_admin`** and add it to **`netadmins`**.

### 11.3 Connect TARANAC to LLDAP

In **TARANAC → Settings → LDAP → New LDAP Configuration (OpenLDAP)**:

* **Server URI:** `ldap://<AWX_VM_IP>:30389`
* **Bind DN:** `uid=taranac_bind,ou=people,dc=lab,dc=local`
* **Search Base:** `dc=lab,dc=local`
* **Selective Group Sync:** `cn=netadmins,ou=groups,dc=lab,dc=local`
* Click **Test Connection** and **Sync Now**, then add `netadmins` to your TARANAC AAA Policy (`General Full Access (priv 15)`).

*Verification:* `ssh awx_ldap_admin@192.168.50.186` lands at `CR1#` (priv 15) and logs a **PASS** in TARANAC.

> [← Back to Project Overview](./README.md)

## 12. Automated Credential Rotation and Runtime Lookup with HashiCorp Vault

We deploy **HashiCorp Vault** on K3s, enable its **LDAP Secrets Engine** to rotate the AWX automation account password every 24 hours, and configure AWX to fetch the live password at runtime using **AppRole**.

### 12.1 Create Service Accounts in LLDAP

* **`vault_bind`** → add to **`lldap_password_manager`** (rotates passwords in LLDAP).
* **`ldap_ansible`** (or `awx`) → add to **`netadmins`** (synced to TARANAC for AWX router logins).

### 12.2 Deploy Vault & Install the Native CLI

Deploy Vault on K3s (NodePort `30820`), install the `vault` CLI on Ubuntu, export `VAULT_ADDR="http://<AWX_VM_IP>:30820"`, initialize (`vault operator init -key-shares=1 -key-threshold=1`), and unseal.

### 12.3 Configure Vault LDAP Rotation & AppRole

```bash
vault secrets enable ldap

vault write sys/policies/password/network-cli-policy policy=- << 'EOF'
length = 20
rule "charset" { charset = "abcdefghijklmnopqrstuvwxyz", min-chars = 4 }
rule "charset" { charset = "ABCDEFGHIJKLMNOPQRSTUVWXYZ", min-chars = 4 }
rule "charset" { charset = "0123456789", min-chars = 4 }
rule "charset" { charset = "!@#%^_-+=", min-chars = 2 }
EOF

vault write ldap/config \
  binddn="uid=vault_bind,ou=people,dc=lab,dc=local" \
  bindpass="<vault-bind-password>" \
  url="ldap://<AWX_VM_IP>:30389" \
  userdn="ou=people,dc=lab,dc=local" \
  userattr="uid" \
  schema="openldap" \
  password_policy="network-cli-policy"

vault write ldap/static-role/vault-ldap-secret-role \
  dn="uid=awx,ou=people,dc=lab,dc=local" \
  username="awx" \
  rotation_period="24h"

vault policy write awx-read-ldap - << 'EOF'
path "ldap/static-cred/vault-ldap-secret-role" {
  capabilities = ["read"]
}
EOF

vault auth enable approle
vault write auth/approle/role/awx-ldap-vault-approle \
  token_policies="awx-read-ldap" \
  token_ttl=10m \
  token_max_ttl=30m

vault read auth/approle/role/awx-ldap-vault-approle/role-id
vault write -f auth/approle/role/awx-ldap-vault-approle/secret-id
```

### 12.4 Link Vault Lookup in AWX

1. Create a **`HashiCorp Vault Secret Lookup`** credential (`Vault-LDAP-Lookup`) pointing to `http://<AWX_VM_IP>:30820` with **API Version: `v1`** and the AppRole `role_id` / `secret_id`.
2. On your `Machine` credential (`LDAP_Credential`), click the **Key** icon next to **Password** and link `Vault-LDAP-Lookup` (`ldap` / `static-cred/vault-ldap-secret-role` / `password`).

*Verification:* Run `vault write -f ldap/rotate-role/vault-ldap-secret-role` and launch `Master-Network-Deploy`—AWX fetches the new password automatically and succeeds.

> [← Back to Project Overview](./README.md)

## 13. Policy-as-Code CI/CD Gate with Open Policy Agent (Conftest)

Before GitHub Actions calls AWX, **Conftest** checks all inventory files against `policies/loopback.rego` to enforce `/32` Router-ID masks (`Lo0` / `Loopback0`) and block duplicate or conflicting IP addresses.

### 13.1 Install Conftest on the Self-Hosted Runner

```bash
LATEST_VERSION=$(curl -s https://api.github.com/repos/open-policy-agent/conftest/releases/latest | grep '"tag_name":' | sed -E 's/.*"v([^"]+)".*/\1/')
wget "https://github.com/open-policy-agent/conftest/releases/download/v${LATEST_VERSION}/conftest_${LATEST_VERSION}_Linux_x86_64.tar.gz"
tar xzf "conftest_${LATEST_VERSION}_Linux_x86_64.tar.gz"
sudo mv conftest /usr/local/bin/
rm -f "conftest_${LATEST_VERSION}_Linux_x86_64.tar.gz" LICENSE README.md
```

### 13.2 Create `policies/loopback.rego`

```bash
mkdir -p policies

cat << 'EOF' > policies/loopback.rego
package main

import rego.v1

is_lo0(name) if {
	replace(lower(name), " ", "") in {"lo0", "loopback0"}
}

get_ip(raw) := split(split(trim_space(raw), " ")[0], "/")[0]

deny contains msg if {
	some file in input
	some iface in file.contents.loopback_interfaces
	is_lo0(iface.name)

	ip_str := trim_space(iface.ipv4)
	not endswith(ip_str, "/32")
	not endswith(ip_str, " 255.255.255.255")

	msg := sprintf("%s (%s): '%s' must use a /32 or 255.255.255.255 mask", [
		file.path, iface.name, iface.ipv4,
	])
}

deny contains msg if {
	some file1 in input
	some file2 in input
	some i, iface1 in file1.contents.loopback_interfaces
	some j, iface2 in file2.contents.loopback_interfaces

	sprintf("%s:%d", [file1.path, i]) < sprintf("%s:%d", [file2.path, j])

	ip := get_ip(iface1.ipv4)
	ip == get_ip(iface2.ipv4)

	msg := sprintf("Duplicate loopback IP '%s' in %s (%s) and %s (%s)", [
		ip, file1.path, iface1.name, file2.path, iface2.name,
	])
}

deny contains msg if {
	some lb_file in input
	some iface in lb_file.contents.loopback_interfaces
	ip := get_ip(iface.ipv4)

	some other_file in input
	other_file.path != lb_file.path
	not other_file.contents.loopback_interfaces

	walk(other_file.contents, [_, val])
	is_string(val)
	get_ip(val) == ip

	msg := sprintf("Conflict: loopback IP '%s' in %s is already used in %s", [
		ip, lb_file.path, other_file.path,
	])
}
EOF
```

*Verification:* Pushing a non-`/32` loopback mask or duplicate IP fails the CI job at the OPA step and never calls AWX.

> [← Back to Project Overview](./README.md)

## 14. Ephemeral GitHub App Tokens with HashiCorp Vault

To replace static SSH Deploy Keys for normal operations, we register a read-only **GitHub App**, load `vault-plugin-secrets-github` into Vault, and mint 1-hour HTTPS tokens on demand for AWX.

### 14.1 Register the GitHub App & Enable the Vault Plugin

1. On GitHub (**Settings** → **Developer settings** → **GitHub Apps**), create an app with **Repository permissions → Contents: Read-only**, install it on your repo, and download the `.pem` private key.
2. Mount `vault-plugin-secrets-github` in `/vault/plugins` via an init container, register its SHA-256 checksum, and enable `github/`:
   ```bash
   PLUGIN_SHA=$(kubectl exec -n vault deploy/vault -c vault -- sha256sum /vault/plugins/vault-plugin-secrets-github | awk '{print $1}')
   vault plugin register -sha256="${PLUGIN_SHA}" -command="vault-plugin-secrets-github" secret github
   vault secrets enable -path=github github

   vault write github/config app_id="<APP_ID>" prv_key=@/tmp/github-app.pem
   shred -u /tmp/github-app.pem

   vault write github/permissionset/awx-github-app - << 'EOF'
   {
     "installation_id": <INSTALLATION_ID>,
     "repositories": ["awx"],
     "permissions": { "contents": "read" }
   }
   EOF
   ```

### 14.2 Create the AppRole & Switch AWX to HTTPS

Create policy `awx-read-github` (`read` on `github/token/awx-github-app`) and AppRole `awx-github-vault-approle`. In AWX:

1. Create `Vault-GitHub-Lookup` (`HashiCorp Vault Secret Lookup`, API `v1`).
2. Create `GitHub App Ephemeral Token` (`Source Control`, Username: `x-access-token`, Password linked to `Vault-GitHub-Lookup` → `github` / `token/awx-github-app` / `token`).
3. Update `Master-Project` to `https://github.com/<user>/<repo>.git` using `GitHub App Ephemeral Token`.

*Verification:* `vault read github/token/awx-github-app` returns a fresh `ghs_...` token and AWX Project Sync succeeds over HTTPS.

> [← Back to Project Overview](./README.md)

## 15. Migrate Single-Node Vault (File) to a 3-Node Raft Cluster on K3s

To add High Availability with zero data loss, we migrate Vault from a single-node `Deployment` (`storage "file"`) to a 3-node `StatefulSet` (`storage "raft"`):

1. **Back up** the existing `vault-data` PVC and Kubernetes manifests, then scale `deploy/vault` to `0`.
2. **Create** the headless `vault-internal` Service (`publishNotReadyAddresses: true`) and pre-create `pvc/data-vault-0`.
3. **Run a one-shot `vault operator migrate` pod** copying `/vault/file` (mounted read-write so Vault can write its migration lock) into `/vault/data` (`node_id = "vault-0"`).
4. **Deploy the 3-node `StatefulSet`** (`replicas: 3`) with `retry_join` pointing to `vault-0`, `vault-1`, and `vault-2` via `vault-internal:8200`.
5. **Unseal** `vault-0` first, wait 5 seconds for leader election, then unseal `vault-1` and `vault-2`.
6. **Upgrade `/usr/local/bin/vault-autounseal.sh`** to dynamically discover all Running `app=vault` pods and unseal them in order (`vault-0` first) using `flock`.

*Verification:* `vault operator raft list-peers` lists `vault-0` (`leader`), `vault-1` (`follower`), and `vault-2` (`follower`), and `vault secrets list` shows `ldap/` and `github/` intact.

> [← Back to Project Overview](./README.md)

## 16. Monitor HashiCorp Vault with Prometheus and Grafana

1. **Install Helm** and deploy `kube-prometheus-stack` in namespace `monitoring` with:
   * Grafana on NodePort `30300` with a `1Gi` persistent volume.
   * Prometheus with `serviceMonitorSelectorNilUsesHelmValues: false`, `5d` retention, `2GB` max size, and a `3Gi` PVC.
2. **Enable Prometheus telemetry** in `cm/vault-config` (`unauthenticated_metrics_access = true`, `prometheus_retention_time = "24h"`) and restart the `StatefulSet`.
3. **Create a `ServiceMonitor`** (`vault-raft-metrics`) targeting `svc/vault-internal` (`/v1/sys/metrics?format=prometheus`).
4. **Import Grafana Dashboard ID `25314`** (*Vault / Overview*).

*Verification:* Dashboard `25314` shows live **Unsealed Nodes**, **Total Nodes**, **Active Leases**, and **Response Rate**.

> [← Back to Project Overview](./README.md)

## 17. Centralized LDAP Sign-In for Admin UIs (Vault, AWX, TARANAC & Grafana)

Connect all four admin UIs to LLDAP using separate read-only bind accounts (`lldap_strict_readonly`) and dedicated admin groups:

* **Vault (`:30820`):** Bind account `vault_auth_bind` → Group `vault_admin_groups` → `vault-admin` policy.
* **AWX (`:32000`):** Bind account `awx_auth_bind` → Group `awx_admins` → System Administrator (`is_superuser`).
* **TARANAC:** Bind account `taranac_bind` → Group `taranac_admins` → Admin UI full access (`Admin group` ON).
* **Grafana (`:30300`):** Bind account `grafana_auth_bind` → Group `grafana_admins` → Org Admin + Grafana Server Admin.

*Verification:* Log in to each UI in an incognito browser using your LLDAP account and confirm full admin access.

> [← Back to Project Overview](./README.md)

## 18. Monitor Ansible AWX with Prometheus and Grafana

1. In AWX, create a local **`prometheus-metrics`** user with type **`System Auditor`** and generate a **`Read`** token.
2. Save the token in a Kubernetes `Secret` (`awx-metrics-token`, key `token`) in namespace `monitoring`.
3. Create a `ServiceMonitor` (`awx-metrics`) targeting `svc/awx-demo-service` in namespace `awx` (`app.kubernetes.io/component: awx`, `app.kubernetes.io/part-of: awx-demo`, port `http`, path `/api/v2/metrics/`) with Bearer token auth.
4. Import Grafana Dashboard ID **`12609`** (*Ansible AWX*).

*Verification:* `up{service="awx-demo-service"}` returns `1` in Grafana Explore and Dashboard `12609` displays live AWX job counts and capacity.

> [← Back to Project Overview](./README.md)

## 19. Monitor Cisco and Juniper Routers via SNMPv3 (Prometheus & Grafana)

1. **Configure SNMPv3 (`authPriv` SHA / AES-128)** on `CR1` (`192.168.50.186`), `CR2` (`192.168.50.103`), and `JR1` (`192.168.50.200`) using user `prom-snmp` (restricted by `SNMP-RO-ACL` on Cisco IOS).
2. **Verify** with `snmpwalk -v3 -l authPriv -u prom-snmp -a SHA -A '<AUTH_PASS>' -x AES -X '<PRIV_PASS>' <ROUTER_IP> 1.3.6.1.2.1.1.1.0`.
3. **Store credentials** in Kubernetes Secret `snmp-v3-auth` (`snmp-auth.yml`) and create `ConfigMap` `snmp-custom-modules` (`routing-mib.yml` for `sysUpTime`, `sysName`, `bgpPeerState`, and `ospfNbrState`).
4. **Deploy `prometheus-snmp-exporter` (v0.31.0)** via Helm mounting both `snmp-custom-modules` and `snmp-v3-auth` alongside `/etc/snmp_exporter/snmp.yml`.
5. **Import** the custom **Network Devices (SNMPv3)** dashboard into Grafana.

*Verification:* **Devices Up** shows `3`, **Router Uptime** lists `CR1`, `CR2`, and `JR1`, and the interface table displays live `UP`/`DOWN` status.

> [← Back to Project Overview](./README.md)

## 20. Fallback Templates and Outage Resilience Workflows

If **HashiCorp Vault**, **TARANAC (TACACS+)**, or **LLDAP** goes offline, normal AWX jobs fail because they cannot mint GitHub App tokens, fetch rotated LDAP passwords, or authenticate via TACACS+.

To keep network automation running during any control-plane outage, we build an automated **dual-lane failover** setup: GitHub Actions probes all three services on every push and automatically routes between the **Normal Lane** and the **Break-Glass Lane**.

### 20.1 Build Separate Break-Glass AWX Resources (Shared Inventory, Separate Source)

#### Step 1: Add a Static GitHub SSH Deploy Key & AWX Source Control Credential

1. On your AWX VM, generate a dedicated SSH key (or reuse `~/.ssh/awx_github_key` from Section 2):
   ```bash
   ssh-keygen -t ed25519 -C "awx-breakglass-deploy" -f ~/.ssh/awx_breakglass_key -N ""
   ```
2. On **GitHub**, go to **Settings** → **Deploy keys** → **Add deploy key**:
   * **Title:** `AWX Break-Glass Read-Only`
   * **Key:** Paste `~/.ssh/awx_breakglass_key.pub`
   * Leave **Allow write access** unchecked and click **Add key**.
3. In the **AWX Web UI**, go to **Resources** → **Credentials** → **Add**:
   * **Name:** `GitHub Breakglass SSH Key`
   * **Credential Type:** `Source Control`
   * **SCM Private Key:** Paste `~/.ssh/awx_breakglass_key`
   * Click **Save**.

#### Step 2: Create the Break-Glass Project & Uncheck `Update Revision on Launch`

1. Go to **Resources** → **Projects** → **Add**:
   * **Name:** `Breakglass-Project`
   * **Source Control Type:** `Git`
   * **Source Control URL:** `git@github.com:<your-username>/<your-repo>.git`
   * **Source Control Branch/Tag/Commit:** `main`
   * **Source Control Credential:** `GitHub Breakglass SSH Key`
   * **Options:** **Uncheck `Update Revision on Launch`**
   * Click **Save** and note the numeric Project ID from the URL (e.g., `9`).
2. Open your existing Normal Lane project (`Master-Project`) → **Edit**:
   * **Uncheck `Update Revision on Launch`** and click **Save**.
   * Note its numeric Project ID from the URL (e.g., `15`).

#### Step 3: Add a Second Inventory Source to the Shared Inventory & Uncheck `Update on launch`

1. Go to **Resources** → **Inventories** and open your shared **`master_inventory`**.
2. Open the **Sources** tab → click **Add**:
   * **Name:** `Git-Inventory-SSH`
   * **Source:** `Sourced from a Project`
   * **Project:** `Breakglass-Project`
   * **Inventory file:** `inventory/hosts.ini`
   * **Update options:** Check **Overwrite** and **Overwrite variables**, and **uncheck `Update on launch`**.
   * Click **Save** and note the numeric Inventory Source ID from the URL (e.g., `23`).
3. Open your existing Normal Lane source (`Git-Inventory-GitHub-App`) → **Edit**:
   * **Uncheck `Update on launch`** and click **Save**.
   * Note its numeric Inventory Source ID from the URL (e.g., `14`).

> **Why uncheck both options?** Because both inventory sources live inside the same shared `master_inventory`, leaving **Update on launch** checked causes AWX to sync *every* source when any job launches. During a Vault outage, `breakglass_job_template` would still trigger `Git-Inventory-GitHub-App` and fail. Unchecking both lets GitHub Actions sync only the active lane's Project and Inventory Source via API before launching the job.

#### Step 4: Create a Local Break-Glass Machine Credential

1. Go to **Resources** → **Credentials** → **Add**:
   * **Name:** `Router-Breakglass-Local`
   * **Credential Type:** `Machine`
   * **Username:** `admin` *(local router account)*
   * **Password:** `<router-local-password>` *(stored directly in AWX—no Vault lookup)*
   * Click **Save**.

#### Step 5: Create the Break-Glass Job Template

1. Go to **Resources** → **Templates** → **Add** → **Add job template**:
   * **Name:** `breakglass_job_template`
   * **Job Type:** `Run`
   * **Inventory:** `master_inventory`
   * **Project:** `Breakglass-Project`
   * **Execution Environment:** `Multi-Vendor Network EE`
   * **Playbook:** `site.yml`
   * **Credentials:** `Router-Breakglass-Local`
   * **Job Tags:** Leave blank and check **Prompt on launch**
   * **Extra Variables (YAML):**
     ```yaml
     cisco_breakglass_ssh_port: 2222
     ```
2. Click **Save** and note the numeric Template ID from the URL (e.g., `21`).

#### Step 6: Grant Bot Permissions

1. Grant `github-actions-bot` the **`Execute`** role on `breakglass_job_template` (**Access** → **Add**).
2. Grant `github-actions-bot` the **`Update`** role on both Projects (`Master-Project` and `Breakglass-Project`) and on `master_inventory` so the CI runner can trigger Project and Inventory syncs via API.

### 20.2 Refactor GitHub Actions CI Workflow (Using GitHub Secrets)

Never hardcode sensitive URLs, internal IPs, or API tokens inside `.github/workflows/trigger-awx.yml`.

#### Step 1: Add Repository Secrets in GitHub

In your GitHub repository, go to **Settings** → **Secrets and variables** → **Actions** → **New repository secret** and add:

* `AWX_BASE_URL` — AWX API URL (e.g., `http://<AWX_VM_IP>:32000`)
* `AWX_API_TOKEN` — Least-privilege `github-actions-bot` token
* `VAULT_ADDR` — Vault address (e.g., `http://<AWX_VM_IP>:30820`)
* `TARANAC_IP` — TARANAC server IP
* `LLDAP_IP` — LLDAP server IP
* `LLDAP_PORT` — *(Optional)* LLDAP port (defaults to `3890` if not set; use `30389` for K3s NodePort)

#### Step 2: Find Your AWX Resource IDs

Open each resource in the AWX Web UI and copy the numeric ID from your browser's URL bar:

* **Project ID (`NORMAL_PROJECT_ID` / `BG_PROJECT_ID`):** **Resources → Projects →** click the project → `/#/projects/<ID>/details`
* **Inventory Source ID (`NORMAL_SOURCE_ID` / `BG_SOURCE_ID`):** **Resources → Inventories →** `master_inventory` **→ Sources →** click the source → `/#/inventories/inventory/<inv_id>/sources/<ID>/details`
* **Job Template ID (`NORMAL_TEMPLATE_ID` / `BG_TEMPLATE_ID`):** **Resources → Templates →** click the template → `/#/templates/job_template/<ID>/details`

#### Step 3: Update `.github/workflows/trigger-awx.yml`

Replace `.github/workflows/trigger-awx.yml` with the workflow below and update the six AWX IDs inside the `env:` block:

```yaml
name: Trigger AWX Selectively

on:
  push:
    branches: [main]

jobs:
  trigger:
    runs-on: self-hosted

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4
        with:
          fetch-depth: 2

      - name: OPA Policy Check (Loopback /32 & Duplicate IPs)
        run: |
          {
            echo "hosts_ini_ips:"
            grep -v '^\s*#' inventory/hosts.ini | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}' | sed 's/^/  - /' || true
          } > /tmp/hosts.ini.yml

          conftest test --combine -p policies/ /tmp/hosts.ini.yml $(find inventory -name '*.yml' -o -name '*.yaml')

      - name: Detect changed features and launch AWX
        env:
          AWX_URL: ${{ secrets.AWX_BASE_URL }}
          AWX_TOKEN: ${{ secrets.AWX_API_TOKEN }}
          VAULT_ADDR: ${{ secrets.VAULT_ADDR }}
          TARANAC_IP: ${{ secrets.TARANAC_IP }}
          LLDAP_IP: ${{ secrets.LLDAP_IP }}
          LLDAP_PORT: ${{ secrets.LLDAP_PORT || '3890' }}
          # --- Update your AWX Resource IDs here ---
          NORMAL_PROJECT_ID: 15
          NORMAL_SOURCE_ID: 14
          NORMAL_TEMPLATE_ID: 17
          BG_PROJECT_ID: 9
          BG_SOURCE_ID: 23
          BG_TEMPLATE_ID: 21
        run: |
          # 1. Extract Ansible tags from changed playbooks/vars (exit early if none)
          TAGS=$(git diff --name-only HEAD~1 HEAD \
            | grep -E '^(playbooks/|inventory/host_vars/[^/]+/|inventory/group_vars/all/).*\.yml$' || true)
          TAGS=$(echo "$TAGS" | xargs -r -n1 basename | sed 's/\.yml$//' | sort -u | paste -sd, -)

          if [ -z "$TAGS" ]; then
            echo "No playbook or variable changes detected. Skipping AWX."
            exit 0
          fi

          # Helper: Authenticated AWX API call
          awx_api() {
            curl -fsS -H "Authorization: Bearer ${AWX_TOKEN}" "$@"
          }

          # Helper: Trigger an AWX sync and poll until completion (max 120s)
          sync_and_wait() {
            local resource="$1" id="$2" poll_path="$3" label="$4"
            local update_id status

            update_id=$(awx_api -X POST "${AWX_URL}/api/v2/${resource}/${id}/update/" | jq -r '.project_update // .inventory_update // .id')

            for _ in $(seq 1 40); do
              status=$(awx_api "${AWX_URL}/api/v2/${poll_path}/${update_id}/" | jq -r '.status')
              echo "${label} #${update_id}: ${status}"
              case "$status" in
                successful) return 0 ;;
                failed|error|canceled) exit 1 ;;
              esac
              sleep 3
            done
            echo "${label} #${update_id} timed out (last status: ${status})"
            exit 1
          }

          # 2. Probe control plane (Vault, TARANAC, LLDAP)
          VAULT_HOST="${VAULT_ADDR#http://}"
          VAULT_HOST="${VAULT_HOST#https://}"
          VAULT_HTTP=$(curl -s -o /dev/null -w "%{http_code}" --max-time 3 "http://${VAULT_HOST%/}/v1/sys/health?standbyok=true" || true)
          nc -z -w 2 "${TARANAC_IP}" 49 2>/dev/null && TARANAC_UP=true || TARANAC_UP=false
          nc -z -w 2 "${LLDAP_IP}" "${LLDAP_PORT}" 2>/dev/null && LLDAP_UP=true || LLDAP_UP=false

          # 3. Select Normal vs. Break-Glass lane
          if [ "$VAULT_HTTP" = "200" ] && [ "$TARANAC_UP" = "true" ] && [ "$LLDAP_UP" = "true" ]; then
            echo "Control plane healthy -> Normal lane (Project ${NORMAL_PROJECT_ID}, Source ${NORMAL_SOURCE_ID}, Template ${NORMAL_TEMPLATE_ID})"
            PROJECT_ID="${NORMAL_PROJECT_ID}"
            SOURCE_ID="${NORMAL_SOURCE_ID}"
            TEMPLATE_ID="${NORMAL_TEMPLATE_ID}"
          else
            echo "Outage detected (Vault=${VAULT_HTTP}, TARANAC=${TARANAC_UP}, LLDAP=${LLDAP_UP}) -> Break-Glass lane (Project ${BG_PROJECT_ID}, Source ${BG_SOURCE_ID}, Template ${BG_TEMPLATE_ID})"
            PROJECT_ID="${BG_PROJECT_ID}"
            SOURCE_ID="${BG_SOURCE_ID}"
            TEMPLATE_ID="${BG_TEMPLATE_ID}"
          fi

          # 4. Sync Project -> Sync Inventory -> Launch Job Template
          sync_and_wait "projects" "$PROJECT_ID" "project_updates" "Project sync"
          sync_and_wait "inventory_sources" "$SOURCE_ID" "inventory_updates" "Inventory sync"

          echo "Launching Template ${TEMPLATE_ID} with tags: ${TAGS}"
          awx_api -X POST "${AWX_URL}/api/v2/job_templates/${TEMPLATE_ID}/launch/" \
            -H "Content-Type: application/json" \
            -d "{\"job_tags\": \"${TAGS}\"}"
```

Commit and push:

```bash
git add .github/workflows/trigger-awx.yml
git commit -m "ci: add control-plane health probes and dual-lane AWX failover"
git push origin main
```

### 20.3 Configure Cisco IOS Break-Glass Port (`2222`) & ACL (`CR1` & `CR2`)

**Why this is needed:** When Vault is down but TARANAC is still online, Cisco IOS only falls back from `group TARANAC-GRP` to `local` if TARANAC is *unreachable*. Because TARANAC is up, it actively rejects the local break-glass account and IOS denies login immediately.

#### Step 1: Configure Dedicated Local-Only VTY (`line vty 4`) and ACL on `CR1` and `CR2`

Replace `<AWX_NODE_IP>` with your AWX K3s host IP (`192.168.50.243`):

```ios
configure terminal

aaa authentication login BREAKGLASS local
aaa authorization exec BREAKGLASS local
aaa authorization commands 0  BREAKGLASS local
aaa authorization commands 1  BREAKGLASS local
aaa authorization commands 15 BREAKGLASS local

ip access-list standard BREAKGLASS-AWX-ONLY
 remark Permit AWX K3s Node for Break-Glass Automation
 permit host <AWX_NODE_IP>
 deny   any log

ip ssh port 2222 rotary 1

line vty 4
 rotary 1
 access-class BREAKGLASS-AWX-ONLY in
 login authentication BREAKGLASS
 authorization exec BREAKGLASS
 authorization commands 0  BREAKGLASS
 authorization commands 1  BREAKGLASS
 authorization commands 15 BREAKGLASS
 transport input ssh

end
write memory
```

#### Step 2: Wire the Dynamic SSH Port in Ansible

Add the following line to `inventory/group_vars/cisco_ios.yml` so Cisco routers default to port `22` during normal runs and switch to port `2222` when `breakglass_job_template` injects `cisco_breakglass_ssh_port: 2222` (leaving Juniper `JR1` untouched):

```yaml
ansible_port: "{{ cisco_breakglass_ssh_port | default(22) }}"
```

*Verification:* Test `ssh -p 2222 admin@<CR1_IP>` from the AWX VM and run `show access-lists BREAKGLASS-AWX-ONLY` on the router to confirm the `permit` counter increments while other IPs are blocked.

### 20.4 Configure Juniper Junos Local Fallback (`JR1`)

**Why this is needed:** When LLDAP is offline but TARANAC is still online, configuring `authentication-order [ tacplus ]` causes Junos to block local `admin` password logins upon TACACS+ rejection.

Include `password` in `authentication-order` so Junos falls through to the local database when TARANAC is reachable but rejects break-glass credentials, while keeping normal logins on TARANAC:

```junos
configure
set system authentication-order [ tacplus password ]
commit and-quit
```

*Verification:* Run `show configuration system authentication-order` on `JR1` and confirm it returns `authentication-order [ tacplus password ];`.

### 20.5 Outage Verification Results (All 4 Test Cases Passed)

* **Test Case 1 — Vault Down, TARANAC Up, LLDAP Up:**
  * *1st Try:* Failed on Cisco IOS (`CR1`/`CR2`) because TARANAC was online and actively rejected local credentials.
  * *Solution:* Added dedicated local-only `line vty 4` (`rotary 1`, port `2222`, `BREAKGLASS` AAA, `BREAKGLASS-AWX-ONLY` ACL) and injected `cisco_breakglass_ssh_port: 2222` in `breakglass_job_template`.
  * *Final Result:* **Passed** via `breakglass_job_template`.

* **Test Case 2 — Full Outage (Vault Down, TARANAC Down, LLDAP Down):**
  * *1st Try:* **Passed** on first attempt via `breakglass_job_template` using local break-glass credentials on `CR1`, `CR2` (port `2222`), and `JR1`.

* **Test Case 3 — Vault Up, TARANAC Up, LLDAP Down:**
  * *1st Try:* Failed on Juniper (`JR1`) because TARANAC was online and `authentication-order [ tacplus ]` blocked local `admin` password fallback.
  * *Solution:* Configured `set system authentication-order [ tacplus password ]` on `JR1` so Junos falls through to the local password database upon TACACS+ rejection.
  * *Final Result:* **Passed** via `breakglass_job_template`.

* **Test Case 4 — Vault Up, TARANAC Down, LLDAP Up:**
  * *1st Try:* **Passed** on first attempt via `breakglass_job_template` using local break-glass credentials across all routers.

> [← Back to Project Overview](./README.md)
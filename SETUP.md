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
     *(Note: Once TARANAC priv-15 authorization and `username admin privilege 15` are active in later sections, SSH sessions land directly at `#`, so `ansible_become` is omitted from `inventory/group_vars/cisco_ios.yml`.)*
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
[cisco_ios]
CR1 ansible_host=192.168.50.186
EOF

cat << 'EOF' > inventory/group_vars/cisco_ios.yml
---
ansible_connection: ansible.netcommon.network_cli
ansible_network_os: cisco.ios.ios
EOF

cat << 'EOF' > inventory/host_vars/CR1/hostname.yml
---
router_hostname: CR1-CORE-SG-01
EOF

cat << 'EOF' > inventory/host_vars/CR1/loopback_interfaces.yml
---
loopback_interfaces:
  - name: Loopback0
    description: Router-ID
    ipv4: 10.255.10.11/32
EOF
```

### 8.2 Make Playbooks Variable-Driven

```bash
cat << 'EOF' > playbooks/set_hostname.yml
---
- name: Configure Cisco IOS Hostname from Source of Truth
  hosts: "{{ target_hosts | default('all') }}"
  gather_facts: false

  tasks:
    - name: Merge hostname configuration on the router
      cisco.ios.ios_hostname:
        config:
          hostname: "{{ router_hostname }}"
        state: merged
      when: ansible_network_os == 'cisco.ios.ios'
EOF

cat << 'EOF' > playbooks/create_loopback.yml
---
- name: Configure Cisco IOS Loopback Interfaces from Source of Truth
  hosts: "{{ target_hosts | default('all') }}"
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
      when: ansible_network_os == 'cisco.ios.ios'

    - name: Configure loopback IPv4 address
      cisco.ios.ios_l3_interfaces:
        config:
          - name: "{{ item.name }}"
            ipv4:
              - address: "{{ item.ipv4 }}"
        state: merged
      loop: "{{ loopback_interfaces }}"
      when: ansible_network_os == 'cisco.ios.ios'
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

*Verification:* `CR1` appears automatically under `Git-SOT-Inventory` → **Groups** → `cisco_ios` with its `group_vars` and `host_vars` loaded.

> [← Back to Project Overview](./README.md)

## 9. Multi-Vendor Support (Juniper Junos) and Custom Execution Environment

To manage both legacy **Cisco IOS** (SSH) and **Juniper Junos** (NETCONF via `juniper.device`), we build one **Custom Execution Environment (EE)** and import it into K3s.

> **Why `juniper.device`?** The older `junipernetworks.junos` collection is deprecated. `juniper.device` is officially maintained by Juniper and uses NETCONF/PyEZ (`junos-eznc`).
>
> ![Juniper collection deprecation warning](./assets/juniper-collections.png)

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

RUN ansible-galaxy collection install cisco.ios:11.7.1 juniper.device:2.0.8 ansible.netcommon:8.8.0 -p /usr/share/ansible/collections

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

[juniper_junos]
JR1 ansible_host=192.168.50.200
EOF

cat << 'EOF' > inventory/group_vars/juniper_junos.yml
---
ansible_connection: ansible.netcommon.netconf
ansible_network_os: juniper.device.junos
EOF

cat << 'EOF' > inventory/host_vars/JR1/hostname.yml
---
router_hostname: JR1-CORE-SG
EOF

cat << 'EOF' > inventory/host_vars/JR1/loopback_interfaces.yml
loopback_interfaces:
  - name: lo0
    description: Router-ID
    ipv4: 10.255.10.33/32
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

### 10.4 Update `.github/workflows/trigger-awx.yml` for Dynamic Tag-Based Triggering

Replace the Section 7.3 matrix workflow with a dynamic tag-based workflow targeting `Master-Network-Deploy` (ID `17`). At this stage, AWX still handles Git syncing automatically via **Update Revision on Launch** and **Update on launch** *(later upgraded to OPA policy gating, parallel control-plane probes, and dual-lane API syncs in Section 20.2)*:

```yaml
name: Trigger AWX Selectively (Dynamic Tags)

on:
  push:
    branches: [main]
    paths:
      - 'playbooks/**'
      - 'inventory/**'
      - 'site.yml'

jobs:
  trigger:
    runs-on: self-hosted

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4
        with:
          fetch-depth: 2

      - name: Detect changed features and launch Master-Network-Deploy
        env:
          AWX_URL: ${{ secrets.AWX_BASE_URL }}
          AWX_TOKEN: ${{ secrets.AWX_API_TOKEN }}
          MASTER_TEMPLATE_ID: 17
        run: |
          set -euo pipefail

          CHANGED_FILES=$(git diff --name-only --diff-filter=ACMRT HEAD~1 HEAD \
            | grep -E '^(playbooks/|inventory/host_vars/[^/]+/|inventory/group_vars/all/).*\.yml$' || true)

          TAGS=$(echo "$CHANGED_FILES" | xargs -r -n1 basename | sed 's/\.yml$//' | sort -u | paste -sd, -)

          if [[ -z "$TAGS" ]]; then
            echo "No feature playbook or variable changes detected. Skipping AWX."
            exit 0
          fi

          PAYLOAD=$(jq -nc --arg tags "$TAGS" '{job_tags: $tags}')
          echo "Launching Template ${MASTER_TEMPLATE_ID} with tags: ${TAGS}"

          curl -fsS -X POST "${AWX_URL%/}/api/v2/job_templates/${MASTER_TEMPLATE_ID}/launch/" \
            -H "Authorization: Bearer ${AWX_TOKEN}" \
            -H "Content-Type: application/json" \
            -d "$PAYLOAD"
```

Commit and push:

```bash
git add .github/workflows/trigger-awx.yml
git commit -m "ci: refactor AWX trigger workflow to dynamic tag-based execution"
git push origin main
```

*Verification:* Editing `inventory/host_vars/CR1/loopback_interfaces.yml` launches Template `17` with `job_tags: loopback_interfaces`, skipping `hostname` and `ntp`.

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

We deploy **HashiCorp Vault** on K3s, enable its **LDAP Secrets Engine** to rotate the AWX automation account password every 24 hours, and configure AWX to fetch the live username and password at runtime using **AppRole**.

### 12.1 Create Service Accounts in LLDAP

* **`vault_bind`** → add to **`lldap_password_manager`** (rotates passwords in LLDAP).
* **`awx`** → add to **`netadmins`** (synced to TARANAC for automated AWX router logins).

### 12.2 Deploy Vault & Install the Native CLI on Ubuntu

1. **Install the HashiCorp Vault CLI on your Ubuntu host:**
   ```bash
   sudo apt update && sudo apt install -y gpg wget lsb-release
   wget -O- https://apt.releases.hashicorp.com/gpg | sudo gpg --dearmor -o /usr/share/keyrings/hashicorp-archive-keyring.gpg
   echo "deb [signed-by=/usr/share/keyrings/hashicorp-archive-keyring.gpg] https://apt.releases.hashicorp.com $(lsb_release -cs) main" | sudo tee /etc/apt/sources.list.d/hashicorp.list
   sudo apt update && sudo apt install -y vault
   vault version
   ```
2. **Deploy Vault on K3s** (NodePort `30820`), export `VAULT_ADDR="http://<AWX_VM_IP>:30820"`, initialize (`vault operator init -key-shares=1 -key-threshold=1`), and unseal using the generated unseal key.

### 12.3 Configure Vault LDAP Rotation & AppRole

> **Who uses this AppRole & for what?** **Ansible AWX** (`Vault-LDAP-Lookup` credential) uses the `awx-ldap-vault-approle` AppRole to authenticate to Vault at job runtime and read the live, auto-rotated `awx` router login credentials (`username` and `password`) from `ldap/static-cred/vault-ldap-secret-role`. Its policy (`awx-read-ldap`) is strictly read-only on that single path, keeping router credential retrieval isolated from other Vault engines (such as GitHub App token minting in Section 14).

```bash
vault secrets enable ldap

vault write sys/policies/password/network-cli-policy policy=- << 'EOF'
length = 24
rule "charset" { charset = "abcdefghijklmnopqrstuvwxyz" min-chars = 1 }
rule "charset" { charset = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" min-chars = 1 }
rule "charset" { charset = "0123456789" min-chars = 1 }
rule "charset" { charset = "!@#%^&*-_=+" min-chars = 1 }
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
  token_ttl="15m" \
  token_max_ttl="1h"

vault read auth/approle/role/awx-ldap-vault-approle/role-id
vault write -f auth/approle/role/awx-ldap-vault-approle/secret-id
```

### 12.4 Link Vault Lookup in AWX (Username & Password)

1. Create a **`HashiCorp Vault Secret Lookup`** credential (`Vault-LDAP-Lookup`) pointing to `http://<AWX_VM_IP>:30820` with **API Version: `v1`** and the AppRole `role_id` / `secret_id`.
2. On your `Machine` credential (`LDAP_Credential`), link **both** fields to Vault so neither the username nor the password is stored statically in AWX:
   * **Username:** Click the **Key** icon next to **Username** → link `Vault-LDAP-Lookup` (`ldap` / `static-cred/vault-ldap-secret-role` / `username`).
   * **Password:** Click the **Key** icon next to **Password** → link `Vault-LDAP-Lookup` (`ldap` / `static-cred/vault-ldap-secret-role` / `password`).

*Verification:* Run `vault write -f ldap/rotate-role/vault-ldap-secret-role` and launch `Master-Network-Deploy`—AWX fetches the live username and newly rotated password automatically and succeeds.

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

is_valid_ipv4(ip) if {
	regex.match(`^([0-9]{1,3}\.){3}[0-9]{1,3}$`, ip)
	octets := split(ip, ".")
	count(octets) == 4
	every o in octets {
		n := to_number(o)
		n >= 0
		n <= 255
	}
}

is_valid_ipv4_with_mask(raw) if {
	is_string(raw)
	ip_str := trim_space(raw)
	regex.match(`^([0-9]{1,3}\.){3}[0-9]{1,3}/[0-9]{1,2}$`, ip_str)
	parts := split(ip_str, "/")
	is_valid_ipv4(parts[0])
	prefix := to_number(parts[1])
	prefix >= 0
	prefix <= 32
}

is_valid_ipv4_with_mask(raw) if {
	is_string(raw)
	ip_str := trim_space(raw)
	regex.match(`^([0-9]{1,3}\.){3}[0-9]{1,3}\s+([0-9]{1,3}\.){3}[0-9]{1,3}$`, ip_str)
	parts := regex.split(`\s+`, ip_str)
	count(parts) == 2
	is_valid_ipv4(parts[0])
	is_valid_ipv4(parts[1])
}

is_ipv4_value(raw) if {
	is_string(raw)
	is_valid_ipv4(trim_space(raw))
}

is_ipv4_value(raw) if {
	is_valid_ipv4_with_mask(raw)
}

get_ip(raw) := split(split(trim_space(raw), " ")[0], "/")[0]

deny contains msg if {
	some file in input
	some iface in file.contents.loopback_interfaces
	not is_valid_ipv4_with_mask(iface.ipv4)

	msg := sprintf("%s (%s): '%v' is not a valid IPv4 address with /prefix or subnet mask", [
		file.path, iface.name, iface.ipv4,
	])
}

deny contains msg if {
	some file in input
	some iface in file.contents.loopback_interfaces
	is_lo0(iface.name)
	is_string(iface.ipv4)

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

	is_string(iface1.ipv4)
	is_string(iface2.ipv4)
	ip := get_ip(iface1.ipv4)
	ip == get_ip(iface2.ipv4)

	msg := sprintf("Duplicate loopback IP '%s' in %s (%s) and %s (%s)", [
		ip, file1.path, iface1.name, file2.path, iface2.name,
	])
}

deny contains msg if {
	some lb_file in input
	some iface in lb_file.contents.loopback_interfaces
	is_string(iface.ipv4)
	ip := get_ip(iface.ipv4)

	some other_file in input
	other_file.path != lb_file.path
	not other_file.contents.loopback_interfaces

	walk(other_file.contents, [_, val])
	is_ipv4_value(val)
	get_ip(val) == ip

	msg := sprintf("Conflict: loopback IP '%s' in %s is already used in %s", [
		ip, lb_file.path, other_file.path,
	])
}

deny contains msg if {
	some file in input
	some i, ip1 in file.contents.hosts_ini_ips
	some j, ip2 in file.contents.hosts_ini_ips
	i < j
	trim_space(ip1) == trim_space(ip2)

	msg := sprintf("Duplicate host IP '%s' in %s", [ip1, file.path])
}

deny contains msg if {
	some file in input
	some ip in file.contents.hosts_ini_ips
	not is_valid_ipv4(trim_space(ip))

	msg := sprintf("Invalid IPv4 address '%s' in %s", [ip, file.path])
}
EOF
```

*Verification:* Pushing a non-`/32` loopback mask or duplicate IP fails the CI job at the OPA step and never calls AWX.

> [← Back to Project Overview](./README.md)

## 14. Ephemeral GitHub App Tokens with HashiCorp Vault

To replace static GitHub SSH Deploy Keys in normal operations, we register a read-only **GitHub App**, update `vault.yaml` to download and mount `vault-plugin-secrets-github` via an init container, configure a read-only permission set and isolated AppRole (`awx-github-vault-approle`), and switch AWX to HTTPS sync.

**Required Information from GitHub (to configure in Vault):**
* **App ID (`app_id`):** Numeric ID of your registered GitHub App (from the app's **General** settings page).
* **Private Key (`prv_key`):** Downloaded RSA `.pem` signing key generated under the GitHub App's **Private keys** section (used by Vault to sign JWTs).
* **Installation ID (`installation_id`):** Numeric ID assigned after installing the app on your account/repo (copied from the URL `/settings/installations/<INSTALLATION_ID>`).
* **Repository Name(s) (`repositories`):** Exact repo name(s) the minted tokens are scoped to (e.g., `["awx"]`).
* **Repository Permissions (`permissions`):** Scoped to `contents: read` (read-only Git pull access).

### 14.1 Create & Install the GitHub App on GitHub

1. **Register a New GitHub App:**
   * Open GitHub **Settings** → **Developer settings** → **GitHub Apps** → **New GitHub App**.
   * **GitHub App name:** `<your-unique-app-name>` *(e.g., `awx-sot-vault-sync`)*
   * **Homepage URL:** `https://github.com/<your-username>/<your-repo>`
   * **Webhook:** Uncheck **Active** *(Vault only calls GitHub outbound to mint tokens)*.
   * **Permissions → Repository permissions:** Set **Contents** to `Read-only` *(leave all others as `No access`)*.
   * **Where can this GitHub App be installed?** Select **Only on this account**, then click **Create GitHub App**.
2. **Record the App ID & Generate a Private Key:**
   * Copy the numeric **App ID** (e.g., `5920246`) from the **General** page.
   * Scroll to **Private keys** and click **Generate a private key** to download the `.pem` file.
3. **Install the App & Record the Installation ID:**
   * Click **Install App** → select your account → **Only select repositories** → pick your SOT repo → **Install**.
   * Copy the numeric **Installation ID** from the browser URL (`https://github.com/settings/installations/<INSTALLATION_ID>`).
4. **Copy the Private Key to the AWX VM:**
   ```bash
   scp ~/Downloads/<your-app>.private-key.pem <user>@<AWX_VM_IP>:/tmp/github-app.pem
   ```

*Verification:* Confirm `/tmp/github-app.pem` exists on the AWX VM and you have both the **App ID** and **Installation ID**.

### 14.2 Update `vault.yaml` for the GitHub Secrets Plugin

Add `plugin_directory = "/vault/plugins"` to `vault-config`, add a `download-github-plugin` init container, and mount the shared `vault-plugins` volume:

```bash
cd ~/vault-k3s

cat << 'EOF' > vault.yaml
apiVersion: v1
kind: Namespace
metadata:
  name: vault
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: vault-data
  namespace: vault
spec:
  accessModes:
    - ReadWriteOnce
  storageClassName: local-path
  resources:
    requests:
      storage: 1Gi
---
apiVersion: v1
kind: ConfigMap
metadata:
  name: vault-config
  namespace: vault
data:
  vault.hcl: |
    ui = true
    disable_mlock = true
    plugin_directory = "/vault/plugins"

    storage "file" {
      path = "/vault/file"
    }

    listener "tcp" {
      address     = "0.0.0.0:8200"
      tls_disable = 1
    }

    api_addr = "http://<AWX_VM_IP>:30820"
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: vault
  namespace: vault
spec:
  replicas: 1
  selector:
    matchLabels:
      app: vault
  template:
    metadata:
      labels:
        app: vault
    spec:
      enableServiceLinks: false
      securityContext:
        fsGroup: 1000
      initContainers:
        - name: fix-permissions
          image: busybox:1.36
          command: ["sh", "-c", "chown -R 100:1000 /vault/file"]
          volumeMounts:
            - name: vault-data
              mountPath: /vault/file
        - name: download-github-plugin
          image: curlimages/curl:8.10.1
          command:
            - sh
            - -c
            - |
              curl -fsSL -o /vault/plugins/vault-plugin-secrets-github \
                https://github.com/martinbaillie/vault-plugin-secrets-github/releases/download/v2.3.2/vault-plugin-secrets-github-linux-amd64
              chmod 755 /vault/plugins/vault-plugin-secrets-github
          volumeMounts:
            - name: vault-plugins
              mountPath: /vault/plugins
      containers:
        - name: vault
          image: hashicorp/vault:latest
          args: ["server"]
          ports:
            - containerPort: 8200
              name: http
          env:
            - name: VAULT_ADDR
              value: "http://127.0.0.1:8200"
          volumeMounts:
            - name: vault-data
              mountPath: /vault/file
            - name: vault-config
              mountPath: /vault/config
            - name: vault-plugins
              mountPath: /vault/plugins
      volumes:
        - name: vault-data
          persistentVolumeClaim:
            claimName: vault-data
        - name: vault-config
          configMap:
            name: vault-config
        - name: vault-plugins
          emptyDir: {}
---
apiVersion: v1
kind: Service
metadata:
  name: vault
  namespace: vault
spec:
  type: NodePort
  selector:
    app: vault
  ports:
    - name: http
      port: 8200
      targetPort: 8200
      nodePort: 30820
EOF
```

### 14.3 Roll Out Vault & Verify the Plugin Binary

```bash
kubectl apply -f ~/vault-k3s/vault.yaml
kubectl rollout restart -n vault deploy/vault
kubectl rollout status -n vault deploy/vault
kubectl exec -n vault deploy/vault -c vault -- ls -lh /vault/plugins/vault-plugin-secrets-github
vault status
```

*Verification:* Pod is `1/1 Running`, `/vault/plugins/vault-plugin-secrets-github` is executable, and `vault status` shows `Sealed: false`.

### 14.4 Register & Enable the Vault GitHub Secrets Plugin

```bash
PLUGIN_SHA=$(kubectl exec -n vault deploy/vault -c vault -- sha256sum /vault/plugins/vault-plugin-secrets-github | awk '{print $1}')
echo "$PLUGIN_SHA"

vault plugin register \
  -sha256="${PLUGIN_SHA}" \
  -command="vault-plugin-secrets-github" \
  secret github

vault secrets enable -path=github github
```

*Verification:* `vault secrets list` shows `github/` enabled.

### 14.5 Configure the Signing Key & Permission Set

```bash
vault write github/config \
  app_id="<APP_ID>" \
  prv_key=@/tmp/github-app.pem

shred -u /tmp/github-app.pem

vault write github/permissionset/awx-github-app - << 'EOF'
{
  "installation_id": <INSTALLATION_ID>,
  "repositories": ["awx"],
  "permissions": {
    "contents": "read"
  }
}
EOF
```

*Verification:* `vault read github/token/awx-github-app` returns a fresh `ghs_...` token with `contents: read`.

### 14.6 Create the Scoped Policy & Isolated AppRole

```bash
vault policy write awx-read-github - << 'EOF'
path "github/token/awx-github-app" {
  capabilities = ["read"]
}
EOF

vault write auth/approle/role/awx-github-vault-approle \
  token_policies="awx-read-github" \
  token_ttl=10m \
  token_max_ttl=30m

vault read auth/approle/role/awx-github-vault-approle/role-id
vault write -f auth/approle/role/awx-github-vault-approle/secret-id
```

### 14.7 Configure AWX Lookup & Switch Project to HTTPS

1. **Create `Vault-GitHub-Lookup`** (`Resources` → `Credentials` → `Add`):
   * **Credential Type:** `HashiCorp Vault Secret Lookup`
   * **Server URL:** `http://<AWX_VM_IP>:30820`
   * **AppRole Role ID / Secret ID:** Values from Step 14.6
   * **API Version:** **`v1`**
   * Save and **Test** with Backend `github`, Path `token/awx-github-app`, Key Name `token`.
2. **Create `GitHub App Ephemeral Token`** (`Resources` → `Credentials` → `Add`):
   * **Credential Type:** `Source Control`
   * **Username:** `x-access-token`
   * **Password:** Click the **Key** icon → link `Vault-GitHub-Lookup` (`github` / `token/awx-github-app` / `token`) → Save.
3. **Update `Master-Project`** (`Resources` → `Projects` → `Edit`):
   * **Source Control URL:** `https://github.com/<your-username>/<your-repo>.git`
   * **Source Control Credential:** `GitHub App Ephemeral Token` → Save.

*Verification:* Project Sync and Inventory Sync succeed over HTTPS, and Vault logs show `auth/approle/login` followed by `github/token/awx-github-app`.

> [← Back to Project Overview](./README.md)

## 15. Migrate Single-Node Vault (File) to a 3-Node Raft Cluster on K3s

To move Vault from a single-node `Deployment` (`storage "file"`) to a 3-node High-Availability `StatefulSet` (`storage "raft"`) with zero data loss, we use `vault operator migrate` to copy all secrets engines, policies, and AppRoles into Raft storage.

| Storage Type | Persistence | High Availability (HA) | Best Use Case |
| :--- | :--- | :--- | :--- |
| **`inmem`** *(In-Memory)* | None (all data lost on restart) | No | Ephemeral dev/testing only (`vault server -dev`) |
| **`file`** *(Filesystem)* | Yes (local disk / PVC) | No (single node only) | Simple single-node labs; single point of failure |
| **`raft`** *(Integrated Storage)* | Yes (replicated across node PVCs) | Yes (built-in quorum & failover) | **Recommended** for K3s HA clusters & production; supports online snapshots |

### 15.1 Pre-Migration Checks & Full Backup

```bash
kubectl get all,pvc,cm -n vault
vault status
df -h /var/lib/rancher/k3s/storage

PV_NAME=$(kubectl get pvc vault-data -n vault -o jsonpath='{.spec.volumeName}')
PVC_DIR=$(kubectl get pv "$PV_NAME" -o jsonpath='{.spec.local.path}{.spec.hostPath.path}')
echo "$PVC_DIR"

mkdir -p ~/vault-file-backup
kubectl get deploy,cm,svc,pvc -n vault -o yaml > ~/vault-file-backup/vault-k8s-backup.yaml
sudo tar -czf ~/vault-file-backup/vault-file-data.tar.gz -C "$PVC_DIR" .
ls -lh ~/vault-file-backup/
```

### 15.2 Stop the Single-Node Vault

```bash
kubectl scale deploy/vault -n vault --replicas=0
kubectl get pods -n vault
```

### 15.3 Create the Headless Service & Pre-Create `data-vault-0` PVC

```bash
cat << 'EOF' | kubectl apply -f -
apiVersion: v1
kind: Service
metadata:
  name: vault-internal
  namespace: vault
  labels:
    app: vault
spec:
  clusterIP: None
  publishNotReadyAddresses: true
  ports:
    - name: http
      port: 8200
      targetPort: 8200
    - name: internal
      port: 8201
      targetPort: 8201
  selector:
    app: vault
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: data-vault-0
  namespace: vault
spec:
  accessModes:
    - ReadWriteOnce
  storageClassName: local-path
  resources:
    requests:
      storage: 1Gi
EOF
```

### 15.4 Run `vault operator migrate` (`file` → `raft`)

> **Note:** Do not mount `/vault/file` as `readOnly: true`—Vault writes a temporary migration lock file to the source backend.

```bash
cat << 'EOF' | kubectl apply -f -
apiVersion: v1
kind: Pod
metadata:
  name: vault-migrate
  namespace: vault
spec:
  restartPolicy: Never
  securityContext:
    fsGroup: 1000
  initContainers:
    - name: fix-permissions
      image: busybox:1.36
      command: ["sh", "-c", "rm -rf /vault/data/* && chown -R 100:1000 /vault/data"]
      volumeMounts:
        - name: raft-data
          mountPath: /vault/data
  containers:
    - name: migrate
      image: hashicorp/vault:latest
      securityContext:
        runAsUser: 100
        runAsGroup: 1000
      command:
        - sh
        - -c
        - |
          cat << 'HCL' > /tmp/migrate.hcl
          storage_source "file" {
            path = "/vault/file"
          }
          storage_destination "raft" {
            path    = "/vault/data"
            node_id = "vault-0"
          }
          cluster_addr = "http://vault-0.vault-internal:8201"
          HCL
          vault operator migrate -config=/tmp/migrate.hcl
      volumeMounts:
        - name: old-file-data
          mountPath: /vault/file
        - name: raft-data
          mountPath: /vault/data
  volumes:
    - name: old-file-data
      persistentVolumeClaim:
        claimName: vault-data
    - name: raft-data
      persistentVolumeClaim:
        claimName: data-vault-0
EOF

kubectl logs -n vault -f vault-migrate
kubectl delete pod vault-migrate -n vault
```

### 15.5 Update `vault-config` & Deploy the 3-Node `StatefulSet`

```bash
cat << 'EOF' | kubectl apply -f -
apiVersion: v1
kind: ConfigMap
metadata:
  name: vault-config
  namespace: vault
data:
  vault.hcl: |
    ui = true
    disable_mlock = true
    plugin_directory = "/vault/plugins"

    storage "raft" {
      path = "/vault/data"
      retry_join {
        leader_api_addr = "http://vault-0.vault-internal:8200"
      }
      retry_join {
        leader_api_addr = "http://vault-1.vault-internal:8200"
      }
      retry_join {
        leader_api_addr = "http://vault-2.vault-internal:8200"
      }
    }

    listener "tcp" {
      address         = "0.0.0.0:8200"
      cluster_address = "0.0.0.0:8201"
      tls_disable     = 1
    }
---
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: vault
  namespace: vault
spec:
  serviceName: vault-internal
  replicas: 3
  podManagementPolicy: Parallel
  selector:
    matchLabels:
      app: vault
  template:
    metadata:
      labels:
        app: vault
    spec:
      enableServiceLinks: false
      securityContext:
        fsGroup: 1000
      initContainers:
        - name: fix-permissions
          image: busybox:1.36
          imagePullPolicy: IfNotPresent
          command: ["sh", "-c", "chown -R 100:1000 /vault/data"]
          volumeMounts:
            - name: data
              mountPath: /vault/data
        - name: download-github-plugin
          image: curlimages/curl:8.10.1
          imagePullPolicy: IfNotPresent
          command:
            - sh
            - -c
            - |
              curl -fsSL -o /vault/plugins/vault-plugin-secrets-github \
                https://github.com/martinbaillie/vault-plugin-secrets-github/releases/download/v2.3.2/vault-plugin-secrets-github-linux-amd64
              chmod 755 /vault/plugins/vault-plugin-secrets-github
          volumeMounts:
            - name: vault-plugins
              mountPath: /vault/plugins
      containers:
        - name: vault
          image: hashicorp/vault:latest
          imagePullPolicy: IfNotPresent
          args: ["server"]
          env:
            - name: HOSTNAME
              valueFrom:
                fieldRef:
                  fieldPath: metadata.name
            - name: VAULT_ADDR
              value: "http://127.0.0.1:8200"
            - name: VAULT_RAFT_NODE_ID
              value: "$(HOSTNAME)"
            - name: VAULT_API_ADDR
              value: "http://$(HOSTNAME).vault-internal:8200"
            - name: VAULT_CLUSTER_ADDR
              value: "http://$(HOSTNAME).vault-internal:8201"
          ports:
            - containerPort: 8200
              name: http
            - containerPort: 8201
              name: internal
          volumeMounts:
            - name: data
              mountPath: /vault/data
            - name: vault-config
              mountPath: /vault/config
            - name: vault-plugins
              mountPath: /vault/plugins
      volumes:
        - name: vault-config
          configMap:
            name: vault-config
        - name: vault-plugins
          emptyDir: {}
  volumeClaimTemplates:
    - metadata:
        name: data
      spec:
        accessModes:
          - ReadWriteOnce
        storageClassName: local-path
        resources:
          requests:
            storage: 1Gi
EOF

kubectl get pods -n vault -w
```

### 15.6 Unseal the Cluster & Verify Quorum

```bash
kubectl exec -n vault vault-0 -- vault operator unseal '<YOUR_UNSEAL_KEY>'
sleep 5
kubectl exec -n vault vault-1 -- vault operator unseal '<YOUR_UNSEAL_KEY>'
kubectl exec -n vault vault-2 -- vault operator unseal '<YOUR_UNSEAL_KEY>'

vault status
vault operator raft list-peers
vault secrets list
```

*Verification:* `vault operator raft list-peers` lists `vault-0` (`leader`), `vault-1` (`follower`), and `vault-2` (`follower`), and `vault secrets list` shows `ldap/` and `github/` intact.

### 15.7 Upgrade the Host Auto-Unseal Cron Script for Raft

```bash
sudo cp /usr/local/bin/vault-autounseal.sh /usr/local/bin/vault-autounseal.sh.bak

sudo tee /usr/local/bin/vault-autounseal.sh > /dev/null << 'EOF'
#!/usr/bin/env bash
set -uo pipefail

export PATH="/usr/local/bin:/usr/bin:/bin"
export KUBECONFIG="/etc/rancher/k3s/k3s.yaml"

NAMESPACE="vault"
LABEL_SELECTOR="app=vault"
KEY_FILE="/root/.vault-unseal-key"
LOCK_FILE="/var/run/vault-autounseal.lock"

exec 9>"$LOCK_FILE"
flock -n 9 || exit 0

[[ -r "$KEY_FILE" ]] || exit 1
UNSEAL_KEY="$(tr -d '[:space:]' < "$KEY_FILE")"
[[ -n "$UNSEAL_KEY" ]] || exit 1

mapfile -t PODS < <(
  kubectl get pods -n "$NAMESPACE" -l "$LABEL_SELECTOR" \
    --field-selector=status.phase=Running \
    -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' 2>/dev/null \
  | sort -V
)

[[ ${#PODS[@]} -gt 0 ]] || exit 0

for pod in "${PODS[@]}"; do
  [[ -n "$pod" ]] || continue
  kubectl exec -n "$NAMESPACE" "$pod" -- vault status >/dev/null 2>&1
  rc=$?
  if [[ $rc -eq 2 ]]; then
    kubectl exec -n "$NAMESPACE" "$pod" -- vault operator unseal "$UNSEAL_KEY" >/dev/null 2>&1
    logger -t vault-autounseal "Unsealed $pod"
    [[ "$pod" == "vault-0" ]] && sleep 5
  fi
done
EOF

sudo chmod 700 /usr/local/bin/vault-autounseal.sh
sudo /usr/local/bin/vault-autounseal.sh
```

### 15.8 Post-Migration Cleanup

```bash
kubectl delete deploy/vault -n vault
```

> [← Back to Project Overview](./README.md)

## 16. Monitor HashiCorp Vault with Prometheus and Grafana

### 16.1 Pre-Check Resources, Ports, and Vault Cluster

```bash
df -h / /var/lib/rancher/k3s/storage
kubectl get svc -A | grep NodePort
kubectl get pods,svc -n vault --show-labels
```

### 16.2 Install Helm and Set `KUBECONFIG`

```bash
curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
grep -q 'KUBECONFIG=/etc/rancher/k3s/k3s.yaml' ~/.bashrc || echo 'export KUBECONFIG=/etc/rancher/k3s/k3s.yaml' >> ~/.bashrc
```

### 16.3 Deploy `kube-prometheus-stack` with Persistent Grafana & Disk-Safe Prometheus

```bash
mkdir -p ~/monitoring-k3s && cd ~/monitoring-k3s

cat << 'EOF' > values.yaml
grafana:
  service:
    type: NodePort
    nodePort: 30300

  persistence:
    enabled: true
    storageClassName: local-path
    size: 1Gi

prometheus:
  prometheusSpec:
    serviceMonitorSelectorNilUsesHelmValues: false
    podMonitorSelectorNilUsesHelmValues: false
    scrapeInterval: 30s
    retention: 5d
    retentionSize: "2GB"
    storageSpec:
      volumeClaimTemplate:
        spec:
          storageClassName: local-path
          accessModes: ["ReadWriteOnce"]
          resources:
            requests:
              storage: 3Gi
EOF

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update

helm install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  -f values.yaml
```

Get the default Grafana `admin` password:

```bash
kubectl get secret -n monitoring kube-prometheus-stack-grafana \
  -o jsonpath="{.data.admin-password}" | base64 --decode ; echo
```

### 16.4 Enable Prometheus Metrics in `cm/vault-config`

```bash
cat << 'EOF' | kubectl apply -f -
apiVersion: v1
kind: ConfigMap
metadata:
  name: vault-config
  namespace: vault
data:
  vault.hcl: |
    ui = true
    disable_mlock = true
    plugin_directory = "/vault/plugins"

    storage "raft" {
      path = "/vault/data"
      retry_join {
        leader_api_addr = "http://vault-0.vault-internal:8200"
      }
      retry_join {
        leader_api_addr = "http://vault-1.vault-internal:8200"
      }
      retry_join {
        leader_api_addr = "http://vault-2.vault-internal:8200"
      }
    }

    listener "tcp" {
      address         = "0.0.0.0:8200"
      cluster_address = "0.0.0.0:8201"
      tls_disable     = 1
      telemetry {
        unauthenticated_metrics_access = true
      }
    }

    telemetry {
      prometheus_retention_time = "24h"
      disable_hostname          = true
    }
EOF

kubectl rollout restart statefulset/vault -n vault
kubectl rollout status statefulset/vault -n vault
sudo /usr/local/bin/vault-autounseal.sh
```

*Verification:* `curl -s "${VAULT_ADDR}/v1/sys/metrics?format=prometheus" | grep -E "^vault_core_(unsealed|active)"` returns `1` for `vault_core_unsealed`.

### 16.5 Create the Vault `ServiceMonitor`

```bash
cat << 'EOF' | kubectl apply -f -
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: vault-raft-metrics
  namespace: monitoring
spec:
  namespaceSelector:
    matchNames:
      - vault
  selector:
    matchLabels:
      app: vault
  endpoints:
    - port: http
      path: /v1/sys/metrics
      params:
        format:
          - prometheus
      interval: 30s
EOF
```

### 16.6 Import Grafana Dashboard ID `25314`

1. Open Grafana (`http://<AWX_VM_IP>:30300`) and log in with `admin` and the password from Step 16.3.
2. Go to **Dashboards** → **New** → **Import**, enter ID **`25314`** (*Vault / Overview*), select **Prometheus**, and click **Import**.

*Verification:* Dashboard `25314` displays live **Unsealed Nodes**, **Total Nodes**, **Active Leases**, and **Response Rate**.

> [← Back to Project Overview](./README.md)

## 17. Centralized LDAP Sign-In for Admin UIs (Vault, AWX, TARANAC & Grafana)

Connect all four management UIs to **LLDAP** using isolated read-only bind accounts (`lldap_strict_readonly`) and dedicated admin groups.

### 17.1 Create Admin Groups & Bind Accounts in LLDAP (`http://<AWX_VM_IP>:31717`)

1. Create four admin groups: `vault_admin_groups`, `awx_admins`, `taranac_admins`, `grafana_admins`.
2. Create three read-only bind users (`vault_auth_bind`, `awx_auth_bind`, `grafana_auth_bind`) and add each to **`lldap_strict_readonly`** *(TARANAC reuses `taranac_bind` from Step 11.2)*.
3. Add your personal admin account (e.g., `lawi`) to all four admin groups.

### 17.2 Configure Vault LDAP Sign-In (`auth/ldap/`)

```bash
vault login <INITIAL_ROOT_TOKEN>

vault policy write vault-admin - << 'EOF'
path "*" {
  capabilities = ["create", "read", "update", "delete", "list", "sudo"]
}
EOF

vault auth enable ldap

vault write auth/ldap/config \
  url="ldap://<AWX_VM_IP>:30389" \
  binddn="uid=vault_auth_bind,ou=people,dc=lab,dc=local" \
  bindpass="<vault-auth-bind-password>" \
  userdn="ou=people,dc=lab,dc=local" \
  userattr="uid" \
  userfilter="(&(uid={{.Username}})(objectClass=person))" \
  groupdn="ou=groups,dc=lab,dc=local" \
  groupfilter="(&(member={{.UserDN}})(objectclass=groupOfUniqueNames))" \
  groupattr="cn" \
  discoverdn=false

vault write auth/ldap/groups/vault_admin_groups policies=vault-admin
```

*Verification:* `vault login -method=ldap username=lawi` returns `["default" "vault-admin"]`.

### 17.3 Configure AWX LDAP Sign-In

In AWX (**Settings** → **Authentication** → **LDAP settings** → **Default** → **Edit**):

* **LDAP Server URI:** `ldap://<AWX_VM_IP>:30389`
* **LDAP Bind DN:** `uid=awx_auth_bind,ou=people,dc=lab,dc=local`
* **LDAP Bind Password:** `<awx-auth-bind-password>`
* **LDAP Start TLS:** `Off`
* **LDAP Group Type:** `MemberDNGroupType`
* **LDAP Require Group:** `cn=awx_admins,ou=groups,dc=lab,dc=local`
* **LDAP User Search:** `["ou=people,dc=lab,dc=local", "SCOPE_SUBTREE", "(uid=%(user)s)"]`
* **LDAP Group Search:** `["ou=groups,dc=lab,dc=local", "SCOPE_SUBTREE", "(objectClass=groupOfUniqueNames)"]`
* **LDAP Group Type Parameters:** `{"member_attr": "member", "name_attr": "cn"}`
* **LDAP User Attribute Map:** `{"first_name": "givenName", "last_name": "sn", "email": "mail"}`
* **LDAP User Flags By Group:** `{"is_superuser": ["cn=awx_admins,ou=groups,dc=lab,dc=local"]}`
* **LDAP Organization Map:** `{"NetworkAutomation": {"admins": "cn=awx_admins,ou=groups,dc=lab,dc=local", "users": true}}`

### 17.4 Enable TARANAC Admin UI Sign-In

1. In **TARANAC → Settings → LDAP → `LLDAP Lab` → Edit**, add `cn=taranac_admins,ou=groups,dc=lab,dc=local` under **Selective Group Sync**, save, and click **Sync Now**.
2. In **INFRASTRUCTURE → Identity → Groups**, open `taranac_admins`, toggle **Admin group** ON, and save *(leave it OFF on `netadmins`)*.

### 17.5 Configure Grafana LDAP Sign-In (Helm Upgrade)

```bash
cd ~/monitoring-k3s

cat << 'EOF' > values.yaml
grafana:
  service:
    type: NodePort
    nodePort: 30300

  persistence:
    enabled: true
    storageClassName: local-path
    size: 1Gi

  grafana.ini:
    auth.ldap:
      enabled: true
      config_file: /etc/grafana/ldap.toml
      allow_sign_up: true

  ldap:
    enabled: true
    config: |
      [[servers]]
      host = "lldap.lldap.svc.cluster.local"
      port = 3890
      use_ssl = false
      start_tls = false
      ssl_skip_verify = false

      bind_dn = "uid=grafana_auth_bind,ou=people,dc=lab,dc=local"
      bind_password = """<grafana-auth-bind-password>"""

      search_filter = "(uid=%s)"
      search_base_dns = ["ou=people,dc=lab,dc=local"]

      [servers.attributes]
      name = "givenName"
      surname = "sn"
      username = "uid"
      member_of = "memberOf"
      email = "mail"

      [[servers.group_mappings]]
      group_dn = "cn=grafana_admins,ou=groups,dc=lab,dc=local"
      org_role = "Admin"
      grafana_admin = true

prometheus:
  prometheusSpec:
    serviceMonitorSelectorNilUsesHelmValues: false
    podMonitorSelectorNilUsesHelmValues: false
    scrapeInterval: 30s
    retention: 5d
    retentionSize: "2GB"
    storageSpec:
      volumeClaimTemplate:
        spec:
          storageClassName: local-path
          accessModes: ["ReadWriteOnce"]
          resources:
            requests:
              storage: 3Gi
EOF

helm upgrade kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  --namespace monitoring -f values.yaml

kubectl rollout status deployment/kube-prometheus-stack-grafana -n monitoring
```

*Verification:* Log in to all four UIs in an incognito browser using your LLDAP account and confirm full admin access.

> [← Back to Project Overview](./README.md)

## 18. Monitor Ansible AWX with Prometheus and Grafana

### 18.1 Basic Pre-Checks

```bash
kubectl get pods,svc -n awx
kubectl get pods -n monitoring
kubectl get prometheus -n monitoring -o jsonpath='{.items[0].spec.serviceMonitorSelector}{"\n"}'
```

### 18.2 Create a Read-Only Metrics User & Token in AWX

1. In AWX (**Access** → **Users** → **Add**), create a local user:
   * **Username:** `prometheus-metrics`
   * **User Type:** **`System Auditor`** *(required—Normal Users get `403 Forbidden` on `/api/v2/metrics/`)*
   * **Organization:** `NetworkAutomation`
2. Open `prometheus-metrics` → **Tokens** → **Add**, set **Scope** to **`Read`**, and copy `<AWX_METRICS_TOKEN>`.

### 18.3 Test the AWX Metrics Endpoint

```bash
curl -s -H "Authorization: Bearer <AWX_METRICS_TOKEN>" \
  http://<AWX_VM_IP>:32000/api/v2/metrics/ | head -n 20
```

### 18.4 Store the AWX Token in a Kubernetes Secret

```bash
kubectl create secret generic awx-metrics-token \
  -n monitoring \
  --from-literal=token='<AWX_METRICS_TOKEN>'
```

### 18.5 Check the AWX Service Labels and Port Name

```bash
kubectl get svc awx-demo-service -n awx \
  -o jsonpath='{.metadata.labels}{"\n"}{.spec.ports[*].name}{"\n"}'
```

### 18.6 Create the `awx-metrics` `ServiceMonitor`

```bash
cat << 'EOF' | kubectl apply -f -
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: awx-metrics
  namespace: monitoring
spec:
  namespaceSelector:
    matchNames:
      - awx
  selector:
    matchLabels:
      app.kubernetes.io/component: awx
      app.kubernetes.io/part-of: awx-demo
  endpoints:
    - port: http
      path: /api/v2/metrics/
      interval: 30s
      authorization:
        type: Bearer
        credentials:
          name: awx-metrics-token
          key: token
EOF
```

### 18.7 Verify Live Metrics & Import Grafana Dashboard `12609`

1. Wait 30–60 seconds, then verify in **Grafana → Explore → Prometheus** by running `up{service="awx-demo-service"}` (returns `1`) and `awx_status_total`.
2. Go to **Dashboards** → **New** → **Import**, enter ID **`12609`** (*Ansible AWX*), select **Prometheus**, and click **Import**.

*Verification:* Dashboard `12609` displays live AWX job totals, capacity usage, active sessions, and managed hosts.

> [← Back to Project Overview](./README.md)

## 19. Monitor Cisco and Juniper Routers via SNMPv3 (Prometheus & Grafana)

### 19.1 Basic Pre-Checks

```bash
kubectl get pods -n monitoring

for ip in 192.168.50.186 192.168.50.103 192.168.50.200; do
  ping -c 2 -W 1 "$ip" > /dev/null && echo "$ip: REACHABLE" || echo "$ip: UNREACHABLE"
done

sudo apt update && sudo apt install -y snmp
```

### 19.2 Configure SNMPv3 (`authPriv`) on Target Routers

#### Cisco IOS (`CR1` `192.168.50.186` and `CR2` `192.168.50.103`)

```ios
configure terminal

ip access-list standard SNMP-RO-ACL
 permit <AWX_VM_IP>
!
snmp-server view PROM-VIEW iso included
snmp-server group PROM-RO v3 priv read PROM-VIEW access SNMP-RO-ACL
snmp-server user prom-snmp PROM-RO v3 auth sha <AUTH_PASS> priv aes 128 <PRIV_PASS> access SNMP-RO-ACL

end
write memory
```

#### Juniper Junos (`JR1` `192.168.50.200`)

```junos
configure

set snmp v3 usm local-engine user prom-snmp authentication-sha authentication-password "<AUTH_PASS>"
set snmp v3 usm local-engine user prom-snmp privacy-aes128 privacy-password "<PRIV_PASS>"
set snmp v3 vacm security-to-group security-model usm security-name prom-snmp group PROM-RO
set snmp v3 vacm access group PROM-RO default-context-prefix security-model usm security-level privacy read-view PROM-VIEW
set snmp view PROM-VIEW oid .1 include

commit and-quit
```

### 19.3 Test SNMPv3 Directly from the K3s Host

```bash
for ip in 192.168.50.186 192.168.50.103 192.168.50.200; do
  echo "=== $ip ==="
  snmpwalk -v3 -l authPriv -u prom-snmp \
    -a SHA -A '<AUTH_PASS>' \
    -x AES -X '<PRIV_PASS>' \
    "$ip" 1.3.6.1.2.1.1.1.0
done
```

### 19.4 Store SNMPv3 Credentials in a Kubernetes `Secret`

```bash
mkdir -p ~/monitoring-k3s && cd ~/monitoring-k3s

cat << 'EOF' > snmp-auth.yml
auths:
  router_v3:
    version: 3
    security_level: authPriv
    username: prom-snmp
    auth_protocol: SHA
    password: "<AUTH_PASS>"
    priv_protocol: AES
    priv_password: "<PRIV_PASS>"
EOF

kubectl create secret generic snmp-v3-auth -n monitoring \
  --from-file=snmp-auth.yml --dry-run=client -o yaml | kubectl apply -f -

rm -f snmp-auth.yml
```

### 19.5 Create the Custom `routing_mib` `ConfigMap`

> **Version Note:** `snmp_exporter` v0.31.0 requires `type: InetAddressIPv4` (not `IpAddress`) for IPv4 table indexes.

```bash
cat << 'EOF' | kubectl apply -f -
apiVersion: v1
kind: ConfigMap
metadata:
  name: snmp-custom-modules
  namespace: monitoring
data:
  routing-mib.yml: |
    modules:
      routing_mib:
        walk:
          - 1.3.6.1.2.1.1.3
          - 1.3.6.1.2.1.1.5
          - 1.3.6.1.2.1.15.3.1.2
          - 1.3.6.1.2.1.14.10.1.6
        metrics:
          - name: sysUpTime
            oid: 1.3.6.1.2.1.1.3
            type: gauge
          - name: sysName
            oid: 1.3.6.1.2.1.1.5
            type: DisplayString
          - name: bgpPeerState
            oid: 1.3.6.1.2.1.15.3.1.2
            type: gauge
            indexes:
              - labelname: bgpPeerRemoteAddr
                type: InetAddressIPv4
          - name: ospfNbrState
            oid: 1.3.6.1.2.1.14.10.1.6
            type: gauge
            indexes:
              - labelname: ospfNbrIpAddr
                type: InetAddressIPv4
              - labelname: ospfNbrAddressLessIndex
                type: gauge
EOF
```

### 19.6 Deploy `prometheus-snmp-exporter` with Helm

```bash
cd ~/monitoring-k3s

cat << 'EOF' > snmp-values.yaml
extraArgs:
  - "--config.file=/etc/snmp_exporter/snmp.yml"
  - "--config.file=/etc/snmp_exporter/custom/routing-mib.yml"
  - "--config.file=/etc/snmp_exporter/auth/snmp-auth.yml"

extraConfigmapMounts:
  - name: snmp-custom-modules
    mountPath: /etc/snmp_exporter/custom
    configMap: snmp-custom-modules
    readOnly: true

extraSecretMounts:
  - name: snmp-v3-auth
    mountPath: /etc/snmp_exporter/auth
    secretName: snmp-v3-auth
    readOnly: true

serviceMonitor:
  enabled: true
  namespace: monitoring
  interval: 60s
  scrapeTimeout: 30s
  selector:
    release: kube-prometheus-stack
  module:
    - if_mib
    - routing_mib
  auth:
    - router_v3
  params:
    - name: cisco-186
      target: 192.168.50.186
    - name: cisco-103
      target: 192.168.50.103
    - name: junos-200
      target: 192.168.50.200
  selfMonitor:
    enabled: true
    labels:
      release: kube-prometheus-stack
EOF

helm upgrade --install snmp-exporter prometheus-community/prometheus-snmp-exporter \
  -n monitoring -f snmp-values.yaml
```

### 19.7 Verify Live Scrapes & Prometheus Ingestion

```bash
kubectl run prom-snmp-check --rm -i -q --restart=Never --image=curlimages/curl -n monitoring -- \
  sh -c 'curl -sS "http://kube-prometheus-stack-prometheus.monitoring.svc.cluster.local:9090/api/v1/query?query=sysName"; echo; sleep 1' 2>/dev/null \
  | grep -m1 '^{' \
  | python3 -c 'import sys, json
for r in json.load(sys.stdin)["data"]["result"]:
    m = r["metric"]
    print("{:<16} {:<20} value={}".format(m.get("instance",""), m.get("sysName",""), r["value"][1]))'
```

*Verification:* All three routers (`192.168.50.186`, `192.168.50.103`, `192.168.50.200`) appear with their hostname and `value=1`.

### 19.8 Import the Grafana Dashboard (`network-devices-snmpv3.json`)

In Grafana (`http://<AWX_VM_IP>:30300`) → **Dashboards** → **New** → **Import**, import your `network-devices-snmpv3.json` dashboard (tracking **Devices Up**, **Admin-Up / Oper-Down Interfaces**, **BGP Peers Established**, **OSPF Neighbors Full**, **Router Uptime**, **64-bit Traffic**, **Errors & Discards**, and **Interface Operational Status**).

### 19.9 Add Prometheus Alert Rules (`network-automation-alerts`)

Deploy a `PrometheusRule` (labeled `release: kube-prometheus-stack` so Prometheus Operator loads it) to alert on failed router SNMPv3 scrapes, sealed Vault pods, and failed AWX jobs:

```bash
cat << 'EOF' | kubectl apply -f -
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: network-automation-alerts
  namespace: monitoring
  labels:
    release: kube-prometheus-stack
spec:
  groups:
    - name: network-automation.rules
      rules:
        - alert: SNMPTargetDown
          expr: up{job="snmp-exporter-prometheus-snmp-exporter"} == 0 or absent(sysName{instance="192.168.50.186"}) or absent(sysName{instance="192.168.50.103"}) or absent(sysName{instance="192.168.50.200"})
          for: 3m
          labels:
            severity: warning
          annotations:
            summary: "Router SNMPv3 scrape failed"
            description: "SNMPv3 polling failed or sysName metric is missing for a monitored router."

        - alert: VaultPodSealed
          expr: vault_core_unsealed == 0
          for: 1m
          labels:
            severity: critical
          annotations:
            summary: "Vault pod {{ $labels.pod }} is sealed"
            description: "HashiCorp Vault pod {{ $labels.pod }} has been sealed for over 1 minute."

        - alert: VaultClusterQuorumLow
          expr: count(vault_core_unsealed == 1) < 2
          for: 1m
          labels:
            severity: critical
          annotations:
            summary: "Vault Raft cluster below quorum"
            description: "Fewer than 2 unsealed Vault pods are available."

        - alert: AWXServiceDown
          expr: up{job="awx-demo-service"} == 0
          for: 2m
          labels:
            severity: critical
          annotations:
            summary: "AWX metrics endpoint unreachable"
            description: "Prometheus cannot scrape AWX at /api/v2/metrics/."

        - alert: AWXJobFailed
          expr: increase(awx_status_total{status=~"failed|error"}[10m]) > 0
          for: 0m
          labels:
            severity: warning
          annotations:
            summary: "AWX job {{ $labels.status }} detected"
            description: "One or more AWX jobs entered failed/error state in the last 10 minutes."
EOF
```

*Verification:* Confirm `network-automation.rules` appears in Prometheus **Alerts** (and `health=ok` via `/api/v1/rules`).

### 19.10 Create a Slack App & Wire Alertmanager / GitHub Actions to Slack

#### Step 1: Create a Slack App & Incoming Webhook URL

1. Sign in to your Slack workspace and open [https://api.slack.com/apps](https://api.slack.com/apps).
2. Click **Create New App** → under **From scratch**, choose **Pick features** (*Set up with scopes and events*) → click **Continue**.
3. On **Step 2 of 4** (*What it can do in Slack?*): either search and add **`incoming-webhook`** under **Bot scopes**, or click **Continue** to skip extra scopes for now.
4. On **Step 3 of 4** (*What it can respond to in Slack?*): click **Continue** *(no events are required for webhooks)*.
5. On **Step 4 of 4**: enter an **App Name** (e.g., `AWX Network Alerts`), select your **Workspace**, and click **Create App**.
6. Click **Go to App Settings** → in the left sidebar under **Features**, click **Incoming Webhooks** → toggle **Activate Incoming Webhooks** to **On**.
7. Scroll down and click **Add New Webhook to Workspace**, select the **Slack channel** where alerts should post (e.g., `#network-alerts`), and click **Allow**.
8. Re-open **Features → Incoming Webhooks** (`https://api.slack.com/apps/<APP_ID>/incoming-webhooks`) and click **Copy** next to your generated Webhook URL (`https://hooks.slack.com/services/...`).

#### Step 2: Store the Webhook URL in Kubernetes & Upgrade Alertmanager

Store the Slack Webhook URL in a Kubernetes `Secret` so no secret URL is saved in `values.yaml` or Git:

```bash
kubectl create secret generic slack-webhook \
  -n monitoring \
  --from-literal=url='<SLACK_INCOMING_WEBHOOK_URL>' \
  --dry-run=client -o yaml | kubectl apply -f -
```

Append the `alertmanager:` block below to `~/monitoring-k3s/values.yaml` (keeping your existing `grafana:` and `prometheus:` sections intact) so only our five `network-automation.rules` alerts route to Slack (avoiding default single-node K3s noise):

```yaml
alertmanager:
  alertmanagerSpec:
    secrets:
      - slack-webhook
  config:
    global:
      resolve_timeout: 5m
    route:
      group_by: ['alertname', 'instance', 'pod']
      group_wait: 15s
      group_interval: 2m
      repeat_interval: 1h
      receiver: 'null'
      routes:
        - receiver: 'slack-network-alerts'
          matchers:
            - 'alertname =~ "SNMPTargetDown|VaultPodSealed|VaultClusterQuorumLow|AWXServiceDown|AWXJobFailed"'
    receivers:
      - name: 'null'
      - name: 'slack-network-alerts'
        slack_configs:
          - api_url_file: '/etc/alertmanager/secrets/slack-webhook/url'
            send_resolved: true
            title: '[{{ .Status | toUpper }}] {{ .CommonLabels.alertname }}'
            text: >-
              {{ range .Alerts }}*Severity:* {{ .Labels.severity }}
              *Summary:* {{ .Annotations.summary }}
              *Details:* {{ .Annotations.description }}
              {{ end }}
```

Apply the upgrade:

```bash
helm upgrade kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  --namespace monitoring -f ~/monitoring-k3s/values.yaml
kubectl rollout status statefulset/alertmanager-kube-prometheus-stack-alertmanager -n monitoring
```

#### Step 3: Add the Webhook to GitHub Actions (for AWX Job Completion Alerts)

To also receive direct Slack cards when AWX jobs finish (`successful` / `failed`), add the same Webhook URL as a repository secret in GitHub (**Settings → Secrets and variables → Actions → New repository secret**):

* **Name:** `SLACK_WEBHOOK_URL`
* **Secret:** `<SLACK_INCOMING_WEBHOOK_URL>`

*(See Section `20.2` for the `notify_slack` step in `.github/workflows/trigger-awx.yml`.)*

*Verification:* Post a synthetic `SNMPTargetDown` alert to Alertmanager's `/api/v2/alerts` endpoint (or check `alertmanager_notifications_total{integration="slack"}`) to confirm `[FIRING] SNMPTargetDown` arrives in your Slack channel, and push a variable change to verify the `AWX Job #... -> successful` card arrives.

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
* `LLDAP_PORT` — *(Optional)* LLDAP port (defaults to `30389` for K3s NodePort if not set)
* `SLACK_WEBHOOK_URL` — *(Optional)* Slack Incoming Webhook URL to post AWX job and sync status

#### Step 2: Find Your AWX Resource IDs

Open each resource in the AWX Web UI and copy the numeric ID from your browser's URL bar:

* **Project ID (`NORMAL_PROJECT_ID` / `BG_PROJECT_ID`):** **Resources → Projects →** click the project → `/#/projects/<ID>/details`
* **Inventory Source ID (`NORMAL_SOURCE_ID` / `BG_SOURCE_ID`):** **Resources → Inventories →** `master_inventory` **→ Sources →** click the source → `/#/inventories/inventory/<inv_id>/sources/<ID>/details`
* **Job Template ID (`NORMAL_TEMPLATE_ID` / `BG_TEMPLATE_ID`):** **Resources → Templates →** click the template → `/#/templates/job_template/<ID>/details`

#### Step 3: Update `.github/workflows/trigger-awx.yml`

Replace `.github/workflows/trigger-awx.yml` with the optimized workflow below (which queues overlapping pushes via `concurrency`, probes Vault/TARANAC/LLDAP in parallel, uses a 240s sync timeout with Slack alerts on sync failures/timeouts, groups routers by changed tags, and posts job results to Slack) and update the six AWX IDs inside the `env:` block:

```yaml
name: Trigger AWX Selectively

on:
  push:
    branches: [main]
    paths:
      - 'playbooks/**'
      - 'inventory/**'
      - 'policies/**'
      - 'site.yml'

concurrency:
  group: awx-deploy-${{ github.ref }}
  cancel-in-progress: false

jobs:
  trigger:
    runs-on: self-hosted
    timeout-minutes: 15

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - name: OPA Policy Check (Loopback, IPv4 & Duplicate IPs)
        run: |
          set -euo pipefail
          HOSTS_TMP=$(mktemp /tmp/hosts.ini.XXXXXX.yml)
          trap 'rm -f "$HOSTS_TMP"' EXIT
          {
            echo "hosts_ini_ips:"
            grep -v '^\s*#' inventory/hosts.ini \
              | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}' \
              | sed 's/^/  - /' || true
          } > "$HOSTS_TMP"

          mapfile -t INV_FILES < <(find inventory -type f \( -name '*.yml' -o -name '*.yaml' \))
          conftest test --combine -p policies/ "$HOSTS_TMP" "${INV_FILES[@]}"

      - name: Detect changed features and launch AWX
        env:
          AWX_URL: ${{ secrets.AWX_BASE_URL }}
          AWX_TOKEN: ${{ secrets.AWX_API_TOKEN }}
          VAULT_ADDR: ${{ secrets.VAULT_ADDR }}
          TARANAC_IP: ${{ secrets.TARANAC_IP }}
          LLDAP_IP: ${{ secrets.LLDAP_IP }}
          LLDAP_PORT: ${{ secrets.LLDAP_PORT || '30389' }}
          SLACK_WEBHOOK_URL: ${{ secrets.SLACK_WEBHOOK_URL }}
          EVENT_BEFORE: ${{ github.event.before }}
          EVENT_SHA: ${{ github.sha }}
          # --- Update your AWX Resource IDs here ---
          NORMAL_PROJECT_ID: 15
          NORMAL_SOURCE_ID: 14
          NORMAL_TEMPLATE_ID: 17
          BG_PROJECT_ID: 9
          BG_SOURCE_ID: 23
          BG_TEMPLATE_ID: 21
        run: |
          set -euo pipefail
          AWX_URL="${AWX_URL%/}"

          # 1. Determine accurate git diff range across multi-commit pushes/merges
          if [[ -n "$EVENT_BEFORE" && "$EVENT_BEFORE" != "0000000000000000000000000000000000000000" ]] \
             && git cat-file -e "${EVENT_BEFORE}^{commit}" 2>/dev/null; then
            DIFF_BASE="$EVENT_BEFORE"
          else
            DIFF_BASE="HEAD~1"
          fi

          mapfile -t ALL_CHANGED < <(git diff --name-only "$DIFF_BASE" "$EVENT_SHA")
          mapfile -t ACTIVE_CHANGED < <(git diff --name-only --diff-filter=ACMRT "$DIFF_BASE" "$EVENT_SHA")

          # Sync inventory whenever any file under inventory/ changes (AWX caches host_vars in Postgres)
          NEED_INV_SYNC=false
          NEED_PROJ_SYNC=false
          for f in "${ALL_CHANGED[@]}"; do
            [[ "$f" == inventory/* ]] && NEED_INV_SYNC=true
            [[ "$f" =~ ^(playbooks/|inventory/|site\.yml$) ]] && NEED_PROJ_SYNC=true
          done

          GLOBAL_CHANGE=false
          declare -A ALL_TAGS_MAP=()
          declare -A HOST_TAG_SETS=()
          for f in "${ACTIVE_CHANGED[@]}"; do
            [[ "$f" == *.yml ]] || continue
            base="${f##*/}"
            tag="${base%.yml}"

            if [[ "$f" =~ ^(playbooks/|inventory/group_vars/all/) ]]; then
              GLOBAL_CHANGE=true
              ALL_TAGS_MAP["$tag"]=1
            elif [[ "$f" =~ ^inventory/host_vars/([^/]+)/ ]]; then
              ALL_TAGS_MAP["$tag"]=1
              HOST_TAG_SETS["${BASH_REMATCH[1]}"]+="${tag}"$'\n'
            fi
          done

          if [[ ${#ALL_TAGS_MAP[@]} -eq 0 && "$NEED_INV_SYNC" == false && "$NEED_PROJ_SYNC" == false ]]; then
            echo "No playbook, inventory, or config changes detected. Skipping AWX."
            exit 0
          fi

          # --- Helpers ---
          awx_api() {
            curl -fsS --connect-timeout 5 --max-time 30 \
              -H "Authorization: Bearer ${AWX_TOKEN}" "$@"
          }

          poll_awx() {
            local endpoint="$1" label="$2" max_attempts="$3"
            POLL_STATUS=""
            for ((i = 1; i <= max_attempts; i++)); do
              POLL_STATUS=$(awx_api "${AWX_URL}/api/v2/${endpoint}" | jq -r '.status // empty') || POLL_STATUS="api_error"
              echo "${label}: ${POLL_STATUS}"
              case "$POLL_STATUS" in
                successful) return 0 ;;
                failed|error|canceled) return 1 ;;
              esac
              sleep 3
            done
            echo "${label} timed out (last status: ${POLL_STATUS})"
            POLL_STATUS="timed_out"
            return 1
          }

          notify_slack() {
            local job_id="$1" status="$2" tags="$3" limit="$4" ui_type="${5:-playbook}"
            [[ -n "${SLACK_WEBHOOK_URL:-}" ]] || return 0
            local icon="✅" text msg
            [[ "$status" == "successful" ]] || icon="❌"
            printf -v text '%s *AWX Job #%s* (%s) -> *%s*\n*Tags:* `%s` | *Limit:* `%s` | *Commit:* `%s`\n*Job URL:* %s/#/jobs/%s/%s' \
              "$icon" "$job_id" "$LANE_NAME" "$status" "$tags" "${limit:-ALL}" "${EVENT_SHA:0:7}" "$AWX_URL" "$ui_type" "$job_id"
            msg=$(jq -nc --arg text "$text" '{text: $text}')
            curl -fsS --connect-timeout 5 --max-time 10 -o /dev/null \
              -X POST -H "Content-Type: application/json" -d "$msg" "$SLACK_WEBHOOK_URL" || true
          }

          sync_and_wait() {
            local resource="$1" id="$2" poll_path="$3" label="$4" ui_type="$5" update_id rc=0
            update_id=$(awx_api -X POST "${AWX_URL}/api/v2/${resource}/${id}/update/" \
              | jq -r '.project_update // .inventory_update // .id')
            poll_awx "${poll_path}/${update_id}/" "${label} #${update_id}" 80 || rc=$?
            if [[ "$rc" -ne 0 ]]; then
              notify_slack "$update_id" "${POLL_STATUS:-timed_out}" "$label" "N/A" "$ui_type"
            fi
            return "$rc"
          }

          launch_awx() {
            local tags="$1" limit="$2" payload job_id rc=0
            payload=$(jq -nc --arg tags "$tags" --arg limit "$limit" \
              'if $limit != "" then {job_tags: $tags, limit: $limit} else {job_tags: $tags} end')

            echo "Launching Template ${TEMPLATE_ID} with tags: ${tags} | limit: ${limit:-ALL}"
            job_id=$(awx_api -X POST "${AWX_URL}/api/v2/job_templates/${TEMPLATE_ID}/launch/" \
              -H "Content-Type: application/json" -d "$payload" | jq -r '.job // .id')
            echo "Launched AWX Job #${job_id}"

            poll_awx "jobs/${job_id}/" "Job #${job_id}" 60 || rc=$?
            notify_slack "$job_id" "${POLL_STATUS:-timed_out}" "$tags" "$limit" "playbook"
            return "$rc"
          }

          # 2. Probe control plane in parallel (Vault, TARANAC, LLDAP)
          case "$VAULT_ADDR" in
            http://*|https://*) VAULT_BASE="${VAULT_ADDR%/}" ;;
            *) VAULT_BASE="http://${VAULT_ADDR%/}" ;;
          esac

          PROBE_DIR=$(mktemp -d)
          trap 'rm -rf "$PROBE_DIR"' EXIT
          (curl -s -o /dev/null -w "%{http_code}" --max-time 3 "${VAULT_BASE}/v1/sys/health?standbyok=true" || true) > "$PROBE_DIR/vault" &
          (nc -z -w 2 "$TARANAC_IP" 49 2>/dev/null && echo true || echo false) > "$PROBE_DIR/taranac" &
          (nc -z -w 2 "$LLDAP_IP" "$LLDAP_PORT" 2>/dev/null && echo true || echo false) > "$PROBE_DIR/lldap" &
          wait

          VAULT_HTTP=$(<"$PROBE_DIR/vault")
          TARANAC_UP=$(<"$PROBE_DIR/taranac")
          LLDAP_UP=$(<"$PROBE_DIR/lldap")

          # 3. Select Primary vs. Break-Glass lane
          if [[ "$VAULT_HTTP" == "200" && "$TARANAC_UP" == "true" && "$LLDAP_UP" == "true" ]]; then
            echo "Control plane healthy -> Primary (Project ${NORMAL_PROJECT_ID}, Source ${NORMAL_SOURCE_ID}, Template ${NORMAL_TEMPLATE_ID})"
            LANE_NAME="Primary"
            PROJECT_ID="$NORMAL_PROJECT_ID"
            SOURCE_ID="$NORMAL_SOURCE_ID"
            TEMPLATE_ID="$NORMAL_TEMPLATE_ID"
          else
            echo "::warning::Outage detected (Vault=${VAULT_HTTP}, TARANAC=${TARANAC_UP}, LLDAP=${LLDAP_UP}) -> Break-Glass (Project ${BG_PROJECT_ID}, Source ${BG_SOURCE_ID}, Template ${BG_TEMPLATE_ID})"
            LANE_NAME="Break-Glass"
            PROJECT_ID="$BG_PROJECT_ID"
            SOURCE_ID="$BG_SOURCE_ID"
            TEMPLATE_ID="$BG_TEMPLATE_ID"
          fi

          # 4. Sync Project -> Conditional Inventory Sync -> Selective Job Launch
          sync_and_wait "projects" "$PROJECT_ID" "project_updates" "Project sync" "project"

          if [[ "$NEED_INV_SYNC" == true ]]; then
            sync_and_wait "inventory_sources" "$SOURCE_ID" "inventory_updates" "Inventory sync" "inventory"
          else
            echo "No inventory changes. Skipping Inventory sync."
          fi

          if [[ ${#ALL_TAGS_MAP[@]} -eq 0 ]]; then
            echo "Sync-only change (hosts.ini, vendor group_vars, or site.yml). Skipping Job Template launch."
            exit 0
          fi

          if [[ "$GLOBAL_CHANGE" == true ]]; then
            TAGS=$(printf '%s\n' "${!ALL_TAGS_MAP[@]}" | sort | paste -sd, -)
            launch_awx "$TAGS" ""
          else
            # Group hosts sharing the same changed tag set into a single AWX job
            declare -A TAG_GROUPS=()
            for host in $(printf '%s\n' "${!HOST_TAG_SETS[@]}" | sort); do
              host_tags=$(printf '%s' "${HOST_TAG_SETS[$host]}" | sort -u | paste -sd, -)
              TAG_GROUPS["$host_tags"]+="${TAG_GROUPS[$host_tags]:+,}${host}"
            done
            for tag_set in "${!TAG_GROUPS[@]}"; do
              launch_awx "$tag_set" "${TAG_GROUPS[$tag_set]}"
            done
          fi
```

Commit and push:

```bash
git add .github/workflows/trigger-awx.yml
git commit -m "ci: optimize AWX trigger workflow with concurrency, parallel probes, and sync alerts"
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

> **Security Note:** Because K3s SNATs egress pod traffic behind `<AWX_NODE_IP>`, any pod on that node can reach port `2222`. Rotate the local `admin` password periodically and monitor `line vty 4` / `BREAKGLASS` login events in Loki.

### 20.4 Configure Juniper Junos Local Fallback (`JR1`)

**Why this is needed:** When LLDAP is offline but TARANAC is still online, configuring `authentication-order [ tacplus ]` causes Junos to block local `admin` password logins upon TACACS+ rejection.

Include `password` in `authentication-order` so Junos falls through to the local database when TARANAC is reachable but rejects break-glass credentials, while keeping normal logins on TARANAC:

```junos
configure
set system authentication-order [ tacplus password ]
commit and-quit
```

*Verification:* Run `show configuration system authentication-order` on `JR1` and confirm it returns `authentication-order [ tacplus password ];`.

> **Security Note:** Keeping `password` in `authentication-order` means local `admin` authentication succeeds even when TARANAC is online. Use a strong local `admin` secret (or SSH key auth) and alert on unexpected `authorization info` local logins in Loki.

### 20.5 Outage Verification Results (All 4 Test Cases Passed)

* **Test Case 1 — Full Outage (Vault Down, TARANAC Down, LLDAP Down):**
  * *1st Try:* **Passed** on first attempt via `breakglass_job_template` using local break-glass credentials on `CR1`, `CR2` (port `2222`), and `JR1`.

* **Test Case 2 — Vault Down, TARANAC Up, LLDAP Up:**
  * *1st Try:* Failed on Cisco IOS (`CR1`/`CR2`) because TARANAC was online and actively rejected local credentials.
  * *Solution:* Added dedicated local-only `line vty 4` (`rotary 1`, port `2222`, `BREAKGLASS` AAA, `BREAKGLASS-AWX-ONLY` ACL) and injected `cisco_breakglass_ssh_port: 2222` in `breakglass_job_template`.
  * *Final Result:* **Passed** via `breakglass_job_template`.

* **Test Case 3 — Vault Up, TARANAC Up, LLDAP Down:**
  * *1st Try:* Failed on Juniper (`JR1`) because TARANAC was online and `authentication-order [ tacplus ]` blocked local `admin` password fallback.
  * *Solution:* Configured `set system authentication-order [ tacplus password ]` on `JR1` so Junos falls through to the local password database upon TACACS+ rejection.
  * *Final Result:* **Passed** via `breakglass_job_template`.

* **Test Case 4 — Vault Up, TARANAC Down, LLDAP Up:**
  * *1st Try:* **Passed** on first attempt via `breakglass_job_template` using local break-glass credentials across all routers.

> [← Back to Project Overview](./README.md)

## 21. Centralized Network Syslog with Vector and Grafana Loki

To view real-time router logs (interface flaps, BGP/OSPF events, config changes, and AWX logins) inside Grafana without filling up a small lab disk, we deploy **Grafana Loki** in lightweight `SingleBinary` mode with strict **24-hour log retention** (`1Gi` PVC) and **Vector** as the syslog collector.

> **Why Vector?** Legacy Cisco IOS routers send non-standard syslog headers (sequence numbers and colons) that strict RFC 5424 collectors often drop. Vector accepts raw UDP/TCP syslog, extracts hostnames and vendors cleanly with a few lines of VRL (Vector Remap Language), and pushes directly to Loki.

### 21.1 Pre-Checks & Disk Space Cleanup

Keep the root filesystem below K3s's `85%` garbage-collection threshold before deploying new pods:

```bash
df -h /
kubectl get pods -n monitoring
helm version --short
kubectl get sc
```

If `/` is above `80%`, safely reclaim old Podman build caches (from building the custom AWX EE) and system journals—this does **not** touch your pinned K3s images:

```bash
sudo journalctl --vacuum-size=100M
sudo apt clean
sudo podman system prune -a --volumes -f
df -h /
```

### 21.2 Deploy Grafana Loki (24-Hour Retention, `1Gi` Storage)

Create `loki-values.yaml` with the **Compactor** enabled so Loki automatically deletes log chunks older than 24 hours:

```bash
mkdir -p ~/monitoring-k3s && cd ~/monitoring-k3s

cat << 'EOF' > loki-values.yaml
deploymentMode: SingleBinary

loki:
  auth_enabled: false
  commonConfig:
    replication_factor: 1
  storage:
    type: filesystem
  schemaConfig:
    configs:
      - from: "2024-04-01"
        store: tsdb
        object_store: filesystem
        schema: v13
        index:
          prefix: loki_index_
          period: 24h
  limits_config:
    retention_period: 24h
  compactor:
    working_directory: /var/loki/compactor
    compaction_interval: 10m
    retention_enabled: true
    retention_delete_delay: 2h
    retention_delete_worker_count: 150
    delete_request_store: filesystem

singleBinary:
  replicas: 1
  persistence:
    enabled: true
    size: 1Gi
  resources:
    requests:
      cpu: 100m
      memory: 256Mi
    limits:
      cpu: 500m
      memory: 512Mi

read:
  replicas: 0
write:
  replicas: 0
backend:
  replicas: 0
gateway:
  enabled: false
chunksCache:
  enabled: false
resultsCache:
  enabled: false
test:
  enabled: false
lokiCanary:
  enabled: false
EOF

helm repo add grafana https://grafana.github.io/helm-charts
helm repo update

helm upgrade --install loki grafana/loki \
  --namespace monitoring \
  -f loki-values.yaml
```

*Verification:* Run `kubectl -n monitoring get pods,pvc,svc -l app.kubernetes.io/name=loki` and confirm `loki-0` is `Running`, the `1Gi` PVC is `Bound`, and the `loki` service is listening on port `3100`.

### 21.3 Deploy Vector Syslog Collector

Deploy Vector listening on NodePort `30514` (UDP/TCP) with `externalTrafficPolicy: Local` (preserves real router source IPs) and a VRL transform that extracts Cisco IOS hostnames and tags logs by vendor (`cisco_ios` vs. `juniper_junos`):

```bash
cat << 'EOF' > vector-syslog.yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: vector-config
  namespace: monitoring
data:
  vector.yaml: |
    sources:
      syslog_udp:
        type: socket
        address: 0.0.0.0:514
        mode: udp
      syslog_tcp:
        type: socket
        address: 0.0.0.0:514
        mode: tcp

    transforms:
      parse_network_syslog:
        type: remap
        inputs:
          - syslog_udp
          - syslog_tcp
        source: |
          raw = string!(.message)
          source_ip = string(.host) ?? "unknown"

          parsed, err = parse_syslog(raw)

          if err == null {
            .device = string(parsed.hostname) ?? source_ip
            .severity = string(parsed.severity) ?? "info"
            .message = string(parsed.message) ?? raw
          } else {
            # Extract Cisco IOS hostname when logging origin-id hostname is set
            cisco_host = parse_regex(raw, r'^<\d+>\d+:\s+(?P<host>[A-Za-z0-9._-]+):\s+\*?') ?? {}
            .device = string(cisco_host.host) ?? source_ip
            .severity = "info"
            .message = raw
          }

          if match(raw, r'%[A-Z0-9_]+-\d-[A-Z0-9_]+:') {
            .vendor = "cisco_ios"
          } else if match(raw, r'(junos@2636|mgd|rpd|chassisd|sshd|mib2d|dcd|lacpd|snmpd|kernel|pkid|login|inetd|eventd|craftd|kmd|dfwd|l2ald|pfed|xntpd|dot1xd|syslogd|last message repeated|UI_[A-Z0-9_]+)') {
            .vendor = "juniper_junos"
          } else {
            .vendor = "other"
          }

    sinks:
      loki_out:
        type: loki
        inputs:
          - parse_network_syslog
        endpoint: http://loki.monitoring.svc.cluster.local:3100
        encoding:
          codec: text
        labels:
          job: "network-syslog"
          device: "{{ device }}"
          vendor: "{{ vendor }}"
          severity: "{{ severity }}"
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: vector-syslog
  namespace: monitoring
spec:
  replicas: 1
  selector:
    matchLabels:
      app: vector-syslog
  template:
    metadata:
      labels:
        app: vector-syslog
    spec:
      containers:
        - name: vector
          image: timberio/vector:0.42.0-alpine
          args: ["--config", "/etc/vector/vector.yaml"]
          ports:
            - name: syslog-udp
              containerPort: 514
              protocol: UDP
            - name: syslog-tcp
              containerPort: 514
              protocol: TCP
          resources:
            requests:
              cpu: 50m
              memory: 64Mi
            limits:
              cpu: 300m
              memory: 256Mi
          volumeMounts:
            - name: config
              mountPath: /etc/vector
              readOnly: true
      volumes:
        - name: config
          configMap:
            name: vector-config
---
apiVersion: v1
kind: Service
metadata:
  name: vector-syslog
  namespace: monitoring
spec:
  type: NodePort
  externalTrafficPolicy: Local
  selector:
    app: vector-syslog
  ports:
    - name: syslog-udp
      port: 514
      targetPort: 514
      nodePort: 30514
      protocol: UDP
    - name: syslog-tcp
      port: 514
      targetPort: 514
      nodePort: 30514
      protocol: TCP
EOF

kubectl apply -f vector-syslog.yaml
```

*Verification:* Run `kubectl -n monitoring logs deploy/vector-syslog --tail=20` and confirm `Healthcheck passed` for `loki_out`.

### 21.4 Add Loki in Grafana & Send a Test Log

1. In Grafana (`http://<AWX_VM_IP>:30300`), go to **Connections** → **Data sources** → **Add data source** → **Loki**.
2. Set **Connection URL** to `http://loki.monitoring.svc.cluster.local:3100` and click **Save & test**.
3. Send a test syslog packet from the K3s host:
   ```bash
   echo '<189>102: CR1-CORE-SG-01: *Dec  3 11:25:00.000: %SYS-5-CONFIG_I: Configured from console by vty0' > /dev/udp/127.0.0.1/30514
   ```

*Verification:* Open **Grafana → Explore**, switch the top-left data source dropdown to **Loki**, and run `{job="network-syslog"}`. Confirm the test line appears with `vendor="cisco_ios"` and `device="CR1-CORE-SG-01"`.

### 21.5 Configure Syslog on Cisco IOS & Juniper Junos

#### Cisco IOS (`CR1-CORE-SG-01` and `CR2-CORE-SG-01`)

Enable syslog forwarding, include the router hostname in every packet, and turn on SSH login + config command auditing so AWX runs are logged:

```ios
configure terminal

logging host <AWX_VM_IP> transport udp port 30514
logging trap informational
logging origin-id hostname
service timestamps log datetime msec

login on-success log
login on-failure log

archive
 log config
  logging enable
  hidekeys
  notify syslog

end
write memory
```

#### Juniper Junos (`JR1-CORE-SG`)

Send structured RFC 5424 syslog (`notice`+, `authorization info`, and `change-log info`) to Vector while keeping verbose `interactive-commands` (`show` command chatter) scoped to the local `interactive-commands` file only:

```junos
configure

set system syslog host <Syslog_IP> any notice
set system syslog host <Syslog_IP> authorization info
set system syslog host <Syslog_IP> change-log info
set system syslog host <Syslog_IP> port 30514
set system syslog host <Syslog_IP> structured-data
set system syslog file messages any notice
set system syslog file messages authorization info
set system syslog file interactive-commands interactive-commands any

commit and-quit
```

### 21.6 Build the Grafana Syslog Dashboard

1. Create a new Grafana dashboard (e.g., **Grafana Loki + Vector**) with two **Logs** panels: **Cisco Syslog** and **Juniper Syslog**.
2. In each panel's query editor (**Code** mode), use `line_format` so `device=<hostname>` always displays consistently on every line:
   * **Cisco Syslog:**
     ```logql
     {job="network-syslog", vendor="cisco_ios"} | line_format "device={{.device}}  {{__line__}}"
     ```
   * **Juniper Syslog:**
     ```logql
     {job="network-syslog", vendor="juniper_junos"} | line_format "device={{.device}}  {{__line__}}"
     ```
3. In each panel's right-hand sidebar under **Logs**, toggle **Unique labels** **OFF** to avoid duplicate `device=` or `severity=` pills, then click **Save dashboard**.

*Verification:* Run an AWX job template or bounce a test loopback interface on `CR1-CORE-SG-01`, `CR2-CORE-SG-01`, and `JR1-CORE-SG`. Both panels display clean, real-time logs prefixed with each router's hostname.

> [← Back to Project Overview](./README.md)
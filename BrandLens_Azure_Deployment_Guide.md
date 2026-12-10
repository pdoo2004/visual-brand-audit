# BrandLens: Azure Deployment Guide

This guide describes how to deploy the BrandLens frontend and computer-vision (CV) pipeline to an Azure virtual machine (VM), give the site an Azure DNS name, and enable HTTPS. It follows the configuration used for the project demo and provides the commands needed to reproduce it.

## Deployment overview

| Item | BrandLens demo |
| --- | --- |
| Azure subscription | Azure for Students |
| VM name | `brandlens-demo` |
| Azure region | North Central US |
| Operating system | Ubuntu Server 24.04 LTS, x64 |
| VM administrator | `azureuser` |
| Repository | [pdoo2004/visual-brand-audit](https://github.com/pdoo2004/visual-brand-audit) |
| VM public IP | `20.88.13.175` |
| Azure DNS label | `brandlens-vt-demo` |
| Website | [https://brandlens-vt-demo.northcentralus.cloudapp.azure.com](https://brandlens-vt-demo.northcentralus.cloudapp.azure.com) |

The public IP, SSH key, VM name, and DNS name above belong to the current demo. **When creating a new deployment, use the new VM's values throughout this guide.** A DNS label must be available in the selected Azure region, so a new deployment may need a different label.

The HTTPS site was reported working. The API configuration endpoint was also verified with the real `pipeline` analyzer selected. Image-analysis and subject-detector results should be checked through the testing steps below.

```mermaid
flowchart TD
    Browser["User's browser"] -->|HTTPS| Caddy["Caddy"]
    Caddy --> Frontend["Frontend and Nginx"]
    Frontend -->|"/api"| API["FastAPI"]
    API --> CV["CV pipeline"]
    API -.-> VLM["VLM endpoint: separate setup"]
```

The VM runs the frontend, API, and CV components. The current demo configuration does **not** connect the VLM: its model address is intentionally set to an unavailable placeholder. Krishna's ARC-based VLM requires its own accessible endpoint and configuration.

## 1. Create the Azure virtual machine

1. Sign in to the [Azure portal](https://portal.azure.com/) and select the **Azure for Students** subscription.
2. Open **Virtual machines** and select **Create → Azure virtual machine**.
3. Choose or create a resource group for the project.
4. Use the following settings:

   | Setting | Selection |
   | --- | --- |
   | Virtual machine name | `brandlens-demo` |
   | Region | `North Central US`, or another region permitted for the subscription |
   | Image | Ubuntu Server 24.04 LTS, **x64** |
   | Security type | Trusted launch virtual machines, where available |
   | VM size | An available x64 size with about **2 vCPUs and 8 GiB RAM**, such as `Standard_B2as_v2` if offered |
   | Authentication | SSH public key |
   | Username | `azureuser` |
   | SSH key source | Generate a new key pair, or use an existing public key |
   | SSH key name | For example, `brandlens-key` |

5. Choose a managed OS disk with enough space for the OS, Docker images, Python packages, model cache, and uploaded files. A Standard SSD with 64 GiB is a reasonable starting point for a new demo; adjust to the workload and available budget.
6. Create or select a virtual network, subnet, and public IP. Use a **static public IP** for a stable demo address.
7. Configure inbound network access:

   | Port | Purpose | Access |
   | --- | --- | --- |
   | TCP 22 | SSH administration | Restrict to trusted administrator IP addresses where practical |
   | TCP 80 | HTTP and certificate validation | Public |
   | TCP 443 | HTTPS website | Public |

   The Azure creation screen may allow these to be selected initially. Rules can also be added under the VM's **Networking → Network settings → Create port rule → Inbound port rule**.

8. Review the estimated costs and create the VM. If Azure generates a key pair, download and securely store the private `.pem` file when prompted.
9. Keep the VM running throughout the grading period. Check that automatic shutdown is disabled or scheduled after the required availability window.

The selected subscription may restrict which regions or VM sizes are available. Select an allowed region and an available size.

## 2. Assign a DNS name

1. Open the VM's **Overview** page in Azure.
2. Select its **Public IP address**.
3. Open **Configuration** for the public IP resource.
4. Enter an available **DNS name label**, such as `brandlens-vt-demo`, and select **Save**.
5. Copy the complete **DNS name** displayed by Azure.

For this demo, Azure provided:

```text
brandlens-vt-demo.northcentralus.cloudapp.azure.com
```

The exact name may include different regional or additional components. The name alone provides DNS; HTTPS is configured later in this guide.

## 3. Connect to the VM

### 3.1 Verify the SSH host fingerprint

For a new VM, open **Virtual machine → Run command → RunShellScript** in the Azure portal and run:

```bash
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Compare that fingerprint with the ED25519 fingerprint shown by SSH on the first connection. Accept the host key only when the fingerprints match.

### 3.2 Connect from Windows PowerShell

The demo key was stored locally at the path shown below. Adjust the key path, username, and IP for a different VM:

```powershell
ssh -i "E:\0_Virginia_Tech\Course_Works\Semester_9\CS5934_Capstone_Project\AZURE_Deployment\brandlens-key.pem" azureuser@20.88.13.175
```

Keep the private key accessible only to the authorized administrator. Do not commit it to the repository or share its contents. Commands in the following sections run **inside the VM's SSH terminal** unless noted otherwise.

## 4. Install Docker and clone the repository

In the VM's SSH session, run:

```bash
sudo apt-get update &&
sudo apt-get install -y docker.io docker-compose-v2 git &&
sudo systemctl enable --now docker &&
sudo docker --version &&
sudo docker compose version &&
git clone --depth 1 https://github.com/pdoo2004/visual-brand-audit.git &&
cd visual-brand-audit
```

The project is now located at `~/visual-brand-audit` for `azureuser`. Record the deployed Git commit so the same code can be identified later:

```bash
git rev-parse HEAD
```

The clone uses the repository's default branch at the time of cloning; subsequent GitHub changes do not automatically update the VM.

## 5. Create the Azure application configuration

From the repository directory, create the Azure-specific Dockerfile and Compose file:

```bash
cd ~/visual-brand-audit && python3 - <<'PY'
from pathlib import Path

original = Path("Dockerfile")
dockerfile = Path("Dockerfile.azure")
compose = Path("docker-compose.azure.yml")

if not original.is_file() or not Path("frontend/Dockerfile").is_file():
    raise SystemExit("Project files not found. Check that you are in visual-brand-audit.")

if dockerfile.exists() or compose.exists():
    raise SystemExit("An Azure deployment file already exists; review it before continuing.")

dockerfile.write_text(
    original.read_text(encoding="utf-8")
    + "\nRUN python -m pip install --no-cache-dir "
      "--index-url https://download.pytorch.org/whl/cpu torch torchvision "
      "&& python -m pip install --no-cache-dir transformers\n",
    encoding="utf-8",
)

compose.write_text('''services:
  api:
    build:
      context: .
      dockerfile: Dockerfile.azure
    environment:
      BRANDLENS_HOST: "0.0.0.0"
      BRANDLENS_ANALYZER: "pipeline"
      BRANDLENS_DB_PATH: "data/brandlens.db"
      BRANDLENS_UPLOAD_DIR: "data/uploads/raw"
      BRANDLENS_PROCESSED_DIR: "data/uploads/processed"
      BRANDLENS_RUBRIC_PATH: "config/brand_standards.json"
      BRANDLENS_MODEL_BASE_URL: "http://127.0.0.1:9/v1"
      BRANDLENS_MODEL_NAME: "unavailable"
      BRANDLENS_MODEL_TIMEOUT_S: "5"
      BRANDLENS_MODEL_MAX_RETRIES: "0"
      HF_HOME: "/app/data/huggingface"
    volumes:
      - "./data:/app/data"
      - "./config:/app/config:ro"
    restart: unless-stopped

  frontend:
    build: ./frontend
    ports:
      - "80:80"
    depends_on:
      - api
    restart: unless-stopped
''', encoding="utf-8")

print("Azure deployment files created.")
PY
```

The Azure Dockerfile adds CPU PyTorch, torchvision, and Transformers dependencies for the subject detector. The API uses the real `pipeline` analyzer. Application data and the model cache are stored under `./data`, and the project configuration is mounted read-only.

The model address `http://127.0.0.1:9/v1` is an intentional placeholder for a deployment without an active VLM. The VLM connection is configured separately.

## 6. Build and start the application

Run:

```bash
sudo docker compose -f docker-compose.azure.yml config -q &&
sudo docker compose -f docker-compose.azure.yml build api &&
sudo docker compose -f docker-compose.azure.yml build frontend &&
sudo docker compose -f docker-compose.azure.yml up -d &&
sudo docker compose -f docker-compose.azure.yml ps
```

Allow the API time to initialize, then check its configuration through the frontend proxy:

```bash
curl --fail --silent --show-error \
  --retry 20 --retry-delay 3 --retry-all-errors \
  http://127.0.0.1/api/v1/configuration/files
```

The expected response is JSON with configuration filenames and `"analyzer":"pipeline"`. This check confirms API connectivity; image analysis should still be tested separately.

## 7. Configure HTTPS

### 7.1 Confirm DNS and network access

Make sure:

- The DNS name from Section 2 points to the VM's public IP.
- Azure's inbound rules allow **TCP 80** and **TCP 443**.
- The frontend and API have been built using Section 6.

Caddy uses the DNS name and publicly reachable ports to request and maintain a TLS certificate.

### 7.2 Create the HTTPS files

The following block creates `docker-compose.https.yml` and `Caddyfile.azure` while preserving `docker-compose.azure.yml`.

For a **new VM**, replace `domain` and `expected_ip` in the block with the values from that VM before running it:

```bash
cd ~/visual-brand-audit && python3 - <<'PY'
from pathlib import Path
import socket

domain = "brandlens-vt-demo.northcentralus.cloudapp.azure.com"
expected_ip = "20.88.13.175"

try:
    addresses = {
        result[4][0]
        for result in socket.getaddrinfo(domain, None, socket.AF_INET)
    }
except OSError as error:
    raise SystemExit(f"DNS lookup failed. Wait a few minutes and retry: {error}")

if expected_ip not in addresses:
    raise SystemExit(
        f"DNS points to {sorted(addresses)}, not {expected_ip}. "
        "Check the Azure DNS name and retry."
    )

source = Path("docker-compose.azure.yml")
output = Path("docker-compose.https.yml")
caddyfile = Path("Caddyfile.azure")

if not source.is_file():
    raise SystemExit("docker-compose.azure.yml was not found.")

if output.exists() or caddyfile.exists():
    raise SystemExit(
        "An HTTPS configuration file already exists; review it before continuing."
    )

original = source.read_text(encoding="utf-8")

old = (
    '  frontend:\n'
    '    build: ./frontend\n'
    '    ports:\n'
    '      - "80:80"\n'
)
new = (
    '  frontend:\n'
    '    build: ./frontend\n'
)

if original.count(old) != 1 or "\nvolumes:" in original:
    raise SystemExit(
        "The existing Compose file differs from the configuration expected "
        "by this script; review it before continuing."
    )

caddy_service = """
  caddy:
    image: caddy:2
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - "./Caddyfile.azure:/etc/caddy/Caddyfile:ro"
      - "caddy_data:/data"
      - "caddy_config:/config"
    depends_on:
      - frontend
    restart: unless-stopped

volumes:
  caddy_data:
  caddy_config:
"""

output.write_text(
    original.replace(old, new, 1) + caddy_service,
    encoding="utf-8",
)
caddyfile.write_text(
    f"{domain} {{\n    reverse_proxy frontend:80\n}}\n",
    encoding="utf-8",
)

print("DNS verified.")
print("Created docker-compose.https.yml and Caddyfile.azure.")
PY
```

The HTTPS Compose file moves public access to the Caddy service. Caddy listens on ports 80 and 443 and forwards requests to the frontend on the Docker network. Its certificate and configuration data are stored in named Docker volumes.

### 7.3 Start the HTTPS deployment

```bash
sudo docker compose -f docker-compose.https.yml config -q &&
sudo docker compose -f docker-compose.https.yml pull caddy &&
sudo docker compose -f docker-compose.https.yml up -d --no-build &&
sudo docker compose -f docker-compose.https.yml ps
```

Allow time for Caddy to obtain the certificate. Open the site's **DNS name over HTTPS** in a browser:

[https://brandlens-vt-demo.northcentralus.cloudapp.azure.com](https://brandlens-vt-demo.northcentralus.cloudapp.azure.com)

For a new deployment, open its own Azure DNS name instead. Certificate issuance requires DNS and network access to be correctly configured.

## 8. Test the website and analysis

1. Open the HTTPS address from a browser outside the VM and confirm the frontend loads.
2. Select a brand-standards configuration and upload a public, non-sensitive photo.
3. Run the analysis and inspect the brightness, contrast, and color-palette results.
4. Use an image with a clearly visible person to exercise the framing and sharpness criteria. These depend on a usable subject detection.
5. Inspect the configuration viewer/editor and download workflow.
6. If a tone criterion is selected while the VLM is unavailable, check that the application reports it as needing review.

The first subject-detection request may take longer because model files can be downloaded on first use and inference runs on the VM's CPU. A browser loading and a successful API configuration response do not, on their own, verify every criterion.

An optional subject-detector smoke test can be run inside the API container:

```bash
sudo docker compose -f docker-compose.https.yml exec -T api python -c 'from PIL import Image; from brandlens.cv.subject.rtdetr_detector import RTDetrSubjectDetector; result = RTDetrSubjectDetector().detect(Image.new("RGB", (256, 256), "white")); print("Subject detector ready:", result.source)'
```

This checks that the detector can load and perform inference on a blank image. Use an actual photo and the frontend to assess the complete subject-analysis workflow.

## 9. Routine operation

Run these commands from `~/visual-brand-audit` in the VM's SSH session.

**Show container status:**

```bash
sudo docker compose -f docker-compose.https.yml ps
```

**View recent API and HTTPS proxy logs:**

```bash
sudo docker compose -f docker-compose.https.yml logs --tail=60 api
sudo docker compose -f docker-compose.https.yml logs --tail=60 caddy
```

**Start the existing services:**

```bash
sudo docker compose -f docker-compose.https.yml up -d --no-build
```

The services use Docker's `unless-stopped` restart policy. Docker is enabled to start with the VM. The VM itself must remain running for the website to be available.

## 10. Connect Azure BrandLens to the ARC fine-tuned VLM

By default Compose points tone assessment at an unavailable placeholder (`http://127.0.0.1:9/v1`). ARC GPU nodes are not public, so Azure cannot call them directly. For the grading window, expose vLLM with a reverse tunnel and retarget the API env vars.

```text
Graders → https://brandlens-vt-demo….azure… (UI + API on the VM)
                ↓  BRANDLENS_MODEL_BASE_URL
         Cloudflare quick tunnel (HTTPS)
                ↓
         ARC A100 job: vLLM serving gemma4-12b-b1-merged :8000
```

### 10.1 Start a multi-day serve on ARC

```bash
ssh krishna2026@tinkercliffs1.arc.vt.edu
cd /scratch/krishna2026/vlm/finetune
sbatch scripts/serve_merged_grading.slurm   # 5-day walltime; or use serve_merged.slurm for short demos
squeue -u $USER
# wait until logs show serve_ok; note NODE (e.g. tc-dgx003)
tail -f logs/brandlens-serve12b-grade-<JOBID>.out
```

### 10.2 Publish vLLM with Cloudflare (from a machine that can SSH to ARC)

Keep both processes up for the whole grading window (laptop sleep kills the tunnel).

```powershell
# Terminal A — SSH forward ARC node :8000 to local :8000
ssh -L 8000:<NODE>:8000 krishna2026@tinkercliffs1.arc.vt.edu

# Terminal B — public HTTPS in front of local :8000
cloudflared tunnel --url http://127.0.0.1:8000
```

Copy the `https://….trycloudflare.com` URL. Smoke:

```powershell
curl.exe https://….trycloudflare.com/v1/models
```

Expect the merged model id under `/scratch/.../gemma4-12b-b1-merged`.

For a longer-lived hostname, use a named Cloudflare tunnel instead of a quick tunnel (quick tunnels change URL on every restart).

### 10.3 Point the Azure API at the tunnel

On the Azure VM, edit `docker-compose.https.yml` (or the Compose file you deploy with) so the `api` service uses:

```yaml
BRANDLENS_MODEL_BASE_URL: "https://YOUR-SUBDOMAIN.trycloudflare.com/v1"
BRANDLENS_MODEL_NAME: "/scratch/krishna2026/vlm/finetune/outputs/gemma4-12b-b1-merged"
BRANDLENS_MODEL_TIMEOUT_S: "180"
BRANDLENS_MODEL_MAX_RETRIES: "1"
BRANDLENS_ANALYZER: "pipeline"
```

Use the exact `id` from `/v1/models`. Then recreate the API container:

```bash
sudo docker compose -f docker-compose.https.yml up -d --force-recreate api
sudo docker compose -f docker-compose.https.yml logs --tail=40 api
```

Upload a photo with **Tone and approachability** enabled. If the tunnel or Slurm job dies, tone falls back to needs-review while CV scores still return.

### 10.4 Tear down

```bash
# ARC
scancel <JOBID>
# stop cloudflared + SSH forward on the tunnel host
# Azure: restore placeholder MODEL_* if you want tone off again
```

## 11. Data, VLM, and handover notes

- **VLM:** Placeholder is the safe default. Section 10 is the tested pattern for wiring ARC for a live grading window.
- **Configuration editor:** The current setup mounts `./config` read-only and does not enable server-side configuration saving. Browser-only personal configs and Download / Upload JSON still work. Test the viewer, editing, and download features as needed.
- **Data:** Database files, uploads, processed files, and the model cache are under the VM's `./data` directory. Caddy's certificates are stored in Docker volumes. Back up anything needed before deleting the VM or its disk.
- **Security:** HTTPS encrypts traffic in transit; it does not add application authentication. The demo is publicly accessible, so use non-sensitive test images and keep private keys and secrets out of Git.
- **GitHub handover:** The Azure-specific files in this workflow were created on the VM. Record the deployed commit and add a tested, reusable deployment configuration and instructions to the repository for future teams. Make the VLM address configurable before presenting it as a VLM-enabled deployment.
- **Reproducibility:** The added Python dependencies and the `caddy:2` image tag are not pinned to exact versions. A future rebuild may install newer versions and should be tested. `Dockerfile.azure` is a copy of the project's Dockerfile at the time it is generated; review it when the repository's Dockerfile changes.
- **Cost and cleanup:** Monitor the Azure subscription's usage. After the demo period, back up needed data and deallocate or remove resources that are no longer required. Storage and public IP resources can continue to incur charges even when VM compute is stopped.

## References

- [Microsoft: Create a DNS name for an Azure VM](https://learn.microsoft.com/en-us/azure/virtual-machines/create-fqdn)
- [Microsoft: Azure public IP addresses](https://learn.microsoft.com/en-us/azure/virtual-network/ip-services/public-ip-addresses/)
- [Caddy: Automatic HTTPS](https://caddyserver.com/docs/automatic-https)
- [Caddy: Running with Docker](https://caddyserver.com/docs/running)
- [Docker: Compose up](https://docs.docker.com/reference/cli/docker/compose/up)

